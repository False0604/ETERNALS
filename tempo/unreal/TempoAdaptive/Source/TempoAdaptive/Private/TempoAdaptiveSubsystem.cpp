#include "TempoAdaptiveSubsystem.h"

#include "Dom/JsonObject.h"
#include "Engine/GameInstance.h"
#include "Engine/World.h"
#include "HttpModule.h"
#include "Interfaces/IHttpResponse.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"

namespace
{
	constexpr int32 MinLevel = 1;
	constexpr int32 MaxLevel = 5;
	constexpr float FlowLow = 0.2f;
	constexpr float FlowHigh = 0.7f;
	constexpr float HeatmapW = 800.f;
	constexpr float HeatmapH = 600.f;
}

FTempoDifficulty UTempoAdaptiveSubsystem::LocalDifficulty(int32 Level)
{
	// Mirror of server/levels.py. Keep in step with it.
	static const float Speed[] = {250, 320, 390, 460, 530};
	static const float Acc[] = {0.15f, 0.22f, 0.30f, 0.38f, 0.46f};
	static const float Dmg[] = {0.04f, 0.06f, 0.08f, 0.10f, 0.12f};
	static const int32 Alive[] = {4, 6, 8, 10, 12};
	static const float React[] = {1.0f, 0.8f, 0.6f, 0.45f, 0.3f};
	static const float Flank[] = {0.f, 0.1f, 0.2f, 0.35f, 0.5f};
	static const float Elite[] = {0.f, 0.f, 0.05f, 0.1f, 0.2f};
	static const TCHAR* Chal[] = {TEXT("none"), TEXT("none"), TEXT("hold_zone"), TEXT("headshots"), TEXT("no_pickups")};
	static const float Spawn[] = {1.6f, 1.3f, 1.0f, 0.75f, 0.5f};
	static const int32 HP[] = {1, 1, 2, 2, 3};
	static const float Shooter[] = {0.f, 0.1f, 0.2f, 0.3f, 0.4f};
	static const float Pickup[] = {0.3f, 0.22f, 0.15f, 0.1f, 0.05f};

	const int32 L = FMath::Clamp(Level, MinLevel, MaxLevel);
	const int32 I = L - 1;
	FTempoDifficulty D;
	D.Level = L;
	D.EnemyMoveSpeedCms = Speed[I];
	D.EnemyAccuracy = Acc[I];
	D.DamagePerHit = Dmg[I];
	D.MaxAlive = Alive[I];
	D.ReactionDelayS = React[I];
	D.FlankChance = Flank[I];
	D.EliteRatio = Elite[I];
	D.Challenge = Chal[I];
	D.SpawnInterval = Spawn[I];
	D.EnemyHP = HP[I];
	D.ShooterRatio = Shooter[I];
	D.PickupRate = Pickup[I];
	return D;
}

FTempoDifficulty UTempoAdaptiveSubsystem::ParseParams(const TSharedPtr<FJsonObject>& P, int32 Level)
{
	// Start from the local table so a missing field never leaves a zero.
	FTempoDifficulty D = LocalDifficulty(Level);
	if (!P.IsValid())
	{
		return D;
	}
	double V;
	FString S;
	if (P->TryGetNumberField(TEXT("enemy_move_speed_cms"), V)) D.EnemyMoveSpeedCms = (float)V;
	if (P->TryGetNumberField(TEXT("enemy_accuracy"), V)) D.EnemyAccuracy = (float)V;
	if (P->TryGetNumberField(TEXT("damage_per_hit"), V)) D.DamagePerHit = (float)V;
	if (P->TryGetNumberField(TEXT("max_alive"), V)) D.MaxAlive = FMath::RoundToInt(V);
	if (P->TryGetNumberField(TEXT("reaction_delay_s"), V)) D.ReactionDelayS = (float)V;
	if (P->TryGetNumberField(TEXT("flank_chance"), V)) D.FlankChance = (float)V;
	if (P->TryGetNumberField(TEXT("elite_ratio"), V)) D.EliteRatio = (float)V;
	if (P->TryGetStringField(TEXT("challenge"), S)) D.Challenge = S;
	if (P->TryGetNumberField(TEXT("spawn_interval"), V)) D.SpawnInterval = (float)V;
	if (P->TryGetNumberField(TEXT("enemy_hp"), V)) D.EnemyHP = FMath::RoundToInt(V);
	if (P->TryGetNumberField(TEXT("shooter_ratio"), V)) D.ShooterRatio = (float)V;
	if (P->TryGetNumberField(TEXT("pickup_rate"), V)) D.PickupRate = (float)V;
	return D;
}

double UTempoAdaptiveSubsystem::Now() const
{
	// Game time: respects pause and time dilation, so paused time is not counted.
	const UWorld* World = GetGameInstance() ? GetGameInstance()->GetWorld() : nullptr;
	return World ? World->GetTimeSeconds() : FPlatformTime::Seconds();
}

void UTempoAdaptiveSubsystem::ResetWave()
{
	WaveStart = Now();
	Shots = Hits = 0;
	DamageRatio = 0.f;
	PendingSpotted.Reset();
	Reactions.Reset();
	bHasLastLocation = false;
	DistanceCm = CoverSeconds = TrackedSeconds = 0.0;
	Deaths.Reset();
	DamageByEnemy.Reset();
	Headshots = 0;
	FirstDamageTime = -1.0;
}

// ------------------------------------------------------------------ session

void UTempoAdaptiveSubsystem::StartSession(const FString& PlayerName, bool bConsent)
{
	WaveNo = 0;
	DeathStreak = 0;
	SessionId.Reset();
	Current = LocalDifficulty(3);

	TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
	Body->SetStringField(TEXT("player_name"), PlayerName);
	Body->SetBoolField(TEXT("consent"), bConsent);
	PostJson(TEXT("/api/session"), Body,
		[this](TSharedPtr<FJsonObject> R)
		{
			SessionId = R->GetStringField(TEXT("session_id"));
			PlayerId = R->GetStringField(TEXT("player_id"));
			const int32 Level = R->GetIntegerField(TEXT("level"));
			const TSharedPtr<FJsonObject>* Params = nullptr;
			R->TryGetObjectField(TEXT("params"), Params);
			Current = ParseParams(Params ? *Params : TSharedPtr<FJsonObject>(), Level);
			OnSessionStarted.Broadcast(Current);
		},
		[this]()
		{
			OnSessionStarted.Broadcast(Current);   // offline: start at level 3 with the local table
		});
}

void UTempoAdaptiveSubsystem::BeginWave()
{
	++WaveNo;
	ResetWave();
}

void UTempoAdaptiveSubsystem::EndWave(bool bSurvived)
{
	const float Duration = (float)FMath::Max(0.1, Now() - WaveStart);
	const float Damage = bSurvived ? FMath::Clamp(DamageRatio, 0.f, 1.f) : 1.f;
	DeathStreak = bSurvived ? 0 : DeathStreak + 1;

	if (SessionId.IsEmpty())
	{
		ApplyOffline(bSurvived, Damage);
		return;
	}

	float ReactionMs = 0.f;   // 0 = no enemy engaged; the server treats it as not reported
	if (Reactions.Num() > 0)
	{
		for (float R : Reactions) ReactionMs += R;
		ReactionMs /= Reactions.Num();
	}

	TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
	Body->SetStringField(TEXT("session_id"), SessionId);
	Body->SetNumberField(TEXT("wave_no"), WaveNo);
	Body->SetNumberField(TEXT("level"), Current.Level);
	Body->SetBoolField(TEXT("survived"), bSurvived);
	Body->SetNumberField(TEXT("damage_taken_ratio"), Damage);
	Body->SetNumberField(TEXT("shots"), Shots);
	Body->SetNumberField(TEXT("hits"), FMath::Min(Hits, Shots));
	Body->SetNumberField(TEXT("avg_reaction_ms"), ReactionMs);
	Body->SetNumberField(TEXT("distance_px"), DistanceCm / FMath::Max(CmPerArenaUnit, 0.01f));
	Body->SetNumberField(TEXT("wall_time_ratio"), TrackedSeconds > 0.0 ? FMath::Clamp(CoverSeconds / TrackedSeconds, 0.0, 1.0) : 0.0);
	Body->SetNumberField(TEXT("duration_s"), Duration);
	Body->SetArrayField(TEXT("deaths"), Deaths);
	// optional fields, for coaching
	if (FirstDamageTime >= 0.0)
	{
		Body->SetNumberField(TEXT("time_to_first_damage_s"), FMath::Max(0.0, FirstDamageTime - WaveStart));
	}
	TSharedRef<FJsonObject> ByEnemy = MakeShared<FJsonObject>();
	for (const TPair<FString, float>& P : DamageByEnemy) ByEnemy->SetNumberField(P.Key, P.Value);
	Body->SetObjectField(TEXT("damage_by_enemy"), ByEnemy);
	if (bReportHeadshots) Body->SetNumberField(TEXT("headshots"), FMath::Min(Headshots, FMath::Min(Hits, Shots)));

	PostJson(TEXT("/api/wave"), Body,
		[this](TSharedPtr<FJsonObject> R)
		{
			const int32 Next = R->GetIntegerField(TEXT("next_level"));
			const TSharedPtr<FJsonObject>* Params = nullptr;
			R->TryGetObjectField(TEXT("params"), Params);
			Current = ParseParams(Params ? *Params : TSharedPtr<FJsonObject>(), Next);

			FTempoWaveResult Result;
			Result.bInFlow = R->GetBoolField(TEXT("in_flow"));
			const TArray<TSharedPtr<FJsonValue>>* Belief = nullptr;
			if (R->TryGetArrayField(TEXT("belief"), Belief))
			{
				for (const TSharedPtr<FJsonValue>& B : *Belief) Result.Belief.Add((float)B->AsNumber());
			}
			OnDifficultyChanged.Broadcast(Current, Result);
		},
		[this, bSurvived, Damage]()
		{
			ApplyOffline(bSurvived, Damage);
		});
}

void UTempoAdaptiveSubsystem::ApplyOffline(bool bSurvived, float Damage)
{
	// Simple rule so the game still adapts without the server.
	int32 Next = Current.Level;
	const bool bInFlow = bSurvived && Damage >= FlowLow && Damage <= FlowHigh;
	if (DeathStreak >= 2 || (bSurvived && Damage > FlowHigh)) Next -= 1;
	else if (bSurvived && Damage < FlowLow) Next += 1;
	Current = LocalDifficulty(Next);

	FTempoWaveResult Result;
	Result.bInFlow = bInFlow;
	Result.bOffline = true;
	OnDifficultyChanged.Broadcast(Current, Result);
}

// ------------------------------------------------------------------ telemetry

void UTempoAdaptiveSubsystem::RecordShot(bool bHit)
{
	++Shots;
	if (bHit) ++Hits;
}

void UTempoAdaptiveSubsystem::RecordDamage(float Amount, float MaxHealth)
{
	if (MaxHealth > 0.f && Amount > 0.f)
	{
		DamageRatio += Amount / MaxHealth;
		if (FirstDamageTime < 0.0) FirstDamageTime = Now();
	}
}

void UTempoAdaptiveSubsystem::RecordDamageFrom(float Amount, float MaxHealth, const FString& EnemyType)
{
	RecordDamage(Amount, MaxHealth);
	if (MaxHealth > 0.f && Amount > 0.f)
	{
		DamageByEnemy.FindOrAdd(EnemyType) += Amount / MaxHealth;
	}
}

void UTempoAdaptiveSubsystem::RecordHeadshot()
{
	++Headshots;
}

// ------------------------------------------------------------------ surveys and privacy

void UTempoAdaptiveSubsystem::SubmitWaveRating(int32 WaveNumber, const FString& Answer)
{
	if (SessionId.IsEmpty()) return;
	TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
	Body->SetStringField(TEXT("session_id"), SessionId);
	Body->SetNumberField(TEXT("wave_no"), WaveNumber);
	Body->SetStringField(TEXT("answer"), Answer);
	PostJson(TEXT("/api/survey"), Body, [](TSharedPtr<FJsonObject>) {}, []() {});
}

void UTempoAdaptiveSubsystem::SubmitQuestionnaire(const TMap<FString, int32>& Items)
{
	if (SessionId.IsEmpty() || Items.Num() == 0) return;
	TSharedRef<FJsonObject> Body = MakeShared<FJsonObject>();
	Body->SetStringField(TEXT("session_id"), SessionId);
	TSharedRef<FJsonObject> Ratings = MakeShared<FJsonObject>();
	for (const TPair<FString, int32>& P : Items) Ratings->SetNumberField(P.Key, FMath::Clamp(P.Value, 1, 7));
	Body->SetObjectField(TEXT("items"), Ratings);
	PostJson(TEXT("/api/survey"), Body, [](TSharedPtr<FJsonObject>) {}, []() {});
}

void UTempoAdaptiveSubsystem::ForgetMe()
{
	if (PlayerId.IsEmpty()) return;
	PostJson(TEXT("/api/player/") + PlayerId, MakeShared<FJsonObject>(),
		[this](TSharedPtr<FJsonObject>) { PlayerId.Reset(); SessionId.Reset(); }, []() {}, TEXT("DELETE"));
}

void UTempoAdaptiveSubsystem::RecordEnemySpotted()
{
	PendingSpotted.Add(Now());
}

void UTempoAdaptiveSubsystem::RecordEnemyEngaged()
{
	if (PendingSpotted.Num() > 0)
	{
		const double Ms = (Now() - PendingSpotted[0]) * 1000.0;
		PendingSpotted.RemoveAt(0);
		if (Ms >= 50.0 && Ms <= 5000.0)   // ignore impossible and stale pairs
		{
			Reactions.Add((float)Ms);
		}
	}
}

void UTempoAdaptiveSubsystem::RecordReactionMs(float Ms)
{
	if (Ms > 0.f) Reactions.Add(Ms);
}

void UTempoAdaptiveSubsystem::RecordMovement(FVector Location, bool bNearCover, float DeltaSeconds)
{
	if (bHasLastLocation)
	{
		const double Step = FVector::Dist2D(Location, LastLocation);
		if (Step < 2000.0)   // skip teleports and respawns
		{
			DistanceCm += Step;
		}
	}
	LastLocation = Location;
	bHasLastLocation = true;
	if (DeltaSeconds > 0.f)
	{
		TrackedSeconds += DeltaSeconds;
		if (bNearCover) CoverSeconds += DeltaSeconds;
	}
}

void UTempoAdaptiveSubsystem::RecordPlayerDeath(FVector Location, const FString& EnemyType)
{
	const FVector2D Size = HeatmapMax - HeatmapMin;
	TSharedRef<FJsonObject> D = MakeShared<FJsonObject>();
	D->SetNumberField(TEXT("x"), Size.X > 0 ? (Location.X - HeatmapMin.X) / Size.X * HeatmapW : 0.0);
	D->SetNumberField(TEXT("y"), Size.Y > 0 ? (Location.Y - HeatmapMin.Y) / Size.Y * HeatmapH : 0.0);
	D->SetStringField(TEXT("enemy_type"), EnemyType);
	Deaths.Add(MakeShared<FJsonValueObject>(D));
	bHasLastLocation = false;   // the respawn jump is not movement
}

bool UTempoAdaptiveSubsystem::IsNearCover(AActor* Player, float Radius)
{
	if (!Player || !Player->GetWorld()) return false;
	const FVector Start = Player->GetActorLocation();
	FCollisionQueryParams Params(SCENE_QUERY_STAT(TempoCover), false, Player);
	FHitResult Hit;
	for (int32 I = 0; I < 8; ++I)
	{
		const FVector Dir = FRotator(0.f, I * 45.f, 0.f).Vector();
		if (Player->GetWorld()->LineTraceSingleByChannel(Hit, Start, Start + Dir * Radius, ECC_Visibility, Params))
		{
			return true;
		}
	}
	return false;
}

// ------------------------------------------------------------------ http

void UTempoAdaptiveSubsystem::PostJson(const FString& Path, const TSharedRef<FJsonObject>& Body,
	TFunction<void(TSharedPtr<FJsonObject>)> OnOk, TFunction<void()> OnFail, const FString& Verb)
{
	const TSharedRef<IHttpRequest, ESPMode::ThreadSafe> Req = FHttpModule::Get().CreateRequest();
	Req->SetURL(ServerUrl + Path);
	Req->SetVerb(Verb);
	if (Verb != TEXT("DELETE"))
	{
		FString Payload;
		const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Payload);
		FJsonSerializer::Serialize(Body, Writer);
		Req->SetHeader(TEXT("Content-Type"), TEXT("application/json"));
		Req->SetContentAsString(Payload);
	}
	Req->SetTimeout(RequestTimeoutS);

	TWeakObjectPtr<UTempoAdaptiveSubsystem> WeakThis(this);
	Req->OnProcessRequestComplete().BindLambda(
		[WeakThis, OnOk, OnFail, Path](FHttpRequestPtr, FHttpResponsePtr Resp, bool bConnected)
		{
			UTempoAdaptiveSubsystem* Self = WeakThis.Get();
			if (!Self) return;   // game instance shut down while the request was in flight
			TSharedPtr<FJsonObject> Json;
			const bool bOk = bConnected && Resp.IsValid() && EHttpResponseCodes::IsOk(Resp->GetResponseCode())
				&& FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Resp->GetContentAsString()), Json)
				&& Json.IsValid();
			if (bOk)
			{
				OnOk(Json);
			}
			else
			{
				const FString Err = Resp.IsValid()
					? FString::Printf(TEXT("%s -> HTTP %d: %s"), *Path, Resp->GetResponseCode(), *Resp->GetContentAsString().Left(200))
					: FString::Printf(TEXT("%s -> no response (server down?)"), *Path);
				UE_LOG(LogTemp, Warning, TEXT("Tempo: %s"), *Err);
				Self->OnRequestFailed.Broadcast(Err);
				OnFail();
			}
		});
	Req->ProcessRequest();
}


