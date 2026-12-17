#pragma once

#include "CoreMinimal.h"
#include "Dom/JsonObject.h"
#include "Dom/JsonValue.h"
#include "Interfaces/IHttpRequest.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "TempoAdaptiveTypes.h"
#include "TempoAdaptiveSubsystem.generated.h"

/**
 * Adaptive difficulty for the shooter. One per game instance.
 *
 * Flow per 30 s combat wave:
 *   StartSession(Name)            once, when the player starts  -> OnSessionStarted(Difficulty)
 *   BeginWave()                   when a wave starts
 *   Record...() during the wave   shots, damage, reactions, movement, deaths
 *   EndWave(bSurvived)            when the wave ends            -> OnDifficultyChanged(Difficulty, Result)
 * Apply the Difficulty to spawners / AI before the next wave.
 *
 * If the server cannot be reached, a local rule keeps the game adapting
 * (Result.bOffline = true), so play never blocks on the network.
 */
UCLASS(Config = Game)
class TEMPOADAPTIVE_API UTempoAdaptiveSubsystem : public UGameInstanceSubsystem
{
	GENERATED_BODY()

public:
	// ---------------- configuration (DefaultGame.ini, [/Script/TempoAdaptive.TempoAdaptiveSubsystem]) ----
	/** Tempo server, see tempo/README.md. */
	UPROPERTY(Config, BlueprintReadWrite, Category = "Tempo|Config") FString ServerUrl = TEXT("http://localhost:8000");
	/** Converts Unreal distance to the model's movement scale: 2.5 cm per unit makes a 5 m/s run ~200 units/s. */
	UPROPERTY(Config, BlueprintReadWrite, Category = "Tempo|Config") float CmPerArenaUnit = 2.5f;
	/** World XY box mapped onto the dashboard's 800 x 600 death heatmap. */
	UPROPERTY(Config, BlueprintReadWrite, Category = "Tempo|Config") FVector2D HeatmapMin = FVector2D(-5000.f, -5000.f);
	UPROPERTY(Config, BlueprintReadWrite, Category = "Tempo|Config") FVector2D HeatmapMax = FVector2D(5000.f, 5000.f);
	UPROPERTY(Config, BlueprintReadWrite, Category = "Tempo|Config") float RequestTimeoutS = 5.f;
	/** Set true only if the game calls RecordHeadshot; otherwise no headshot rate is reported. */
	UPROPERTY(Config, BlueprintReadWrite, Category = "Tempo|Config") bool bReportHeadshots = false;

	// ---------------- events ----------------
	UPROPERTY(BlueprintAssignable, Category = "Tempo") FTempoSessionStarted OnSessionStarted;
	UPROPERTY(BlueprintAssignable, Category = "Tempo") FTempoDifficultyChanged OnDifficultyChanged;
	UPROPERTY(BlueprintAssignable, Category = "Tempo") FTempoRequestFailed OnRequestFailed;

	// ---------------- session and waves ----------------
	/** bConsent = false: the player declined data collection. The game still adapts,
	 *  but the server writes nothing about them to disk. Ask before the first session. */
	UFUNCTION(BlueprintCallable, Category = "Tempo") void StartSession(const FString& PlayerName, bool bConsent = true);
	UFUNCTION(BlueprintCallable, Category = "Tempo") void BeginWave();
	/** Ends the wave and sends its telemetry. bSurvived = false if the player died during the wave. */
	UFUNCTION(BlueprintCallable, Category = "Tempo") void EndWave(bool bSurvived);

	// ---------------- telemetry ----------------
	/** Call once per player shot (per trigger pull for automatic weapons: once per bullet). */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") void RecordShot(bool bHit);
	/** Call from the player's damage handler. */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") void RecordDamage(float Amount, float MaxHealth);
	/** An enemy came into the player's view (e.g. AI perception / WasRecentlyRendered). */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") void RecordEnemySpotted();
	/** The player fired at an enemy: pairs with the oldest pending RecordEnemySpotted to time the reaction. */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") void RecordEnemyEngaged();
	/** Alternative to Spotted/Engaged if the game measures reaction time itself. */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") void RecordReactionMs(float Ms);
	/** Call every tick (or every 0.1 s) with the player's location. */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") void RecordMovement(FVector PlayerLocation, bool bNearCover, float DeltaSeconds);
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") void RecordPlayerDeath(FVector Location, const FString& EnemyType);
	/** Like RecordDamage, but also says which enemy type dealt it (for coaching). */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") void RecordDamageFrom(float Amount, float MaxHealth, const FString& EnemyType);
	/** Call when a player hit is a headshot (also call RecordShot(true)). Set bReportHeadshots. */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") void RecordHeadshot();

	// ---------------- player surveys (check the in-flow label, see ai/flow_check.py) ----------------
	/** After a wave: Answer is "too_easy", "about_right" or "too_hard". Ask every 2-3 waves, not every wave. */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Survey") void SubmitWaveRating(int32 WaveNumber, const FString& Answer);
	/** After a session: item name -> rating 1..7, e.g. challenge_skill, absorbed, frustrated. */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Survey") void SubmitQuestionnaire(const TMap<FString, int32>& Items);
	/** Delete everything the server stores about this player. */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Privacy") void ForgetMe();

	/** True if world geometry is within Radius cm of the player in any of 8 horizontal directions. */
	UFUNCTION(BlueprintCallable, Category = "Tempo|Telemetry") static bool IsNearCover(AActor* Player, float Radius = 150.f);

	// ---------------- state ----------------
	UFUNCTION(BlueprintPure, Category = "Tempo") FTempoDifficulty GetDifficulty() const { return Current; }
	UFUNCTION(BlueprintPure, Category = "Tempo") int32 GetLevel() const { return Current.Level; }
	UFUNCTION(BlueprintPure, Category = "Tempo") int32 GetWaveNumber() const { return WaveNo; }
	UFUNCTION(BlueprintPure, Category = "Tempo") bool IsOnline() const { return !SessionId.IsEmpty(); }
	UFUNCTION(BlueprintPure, Category = "Tempo") FString GetPlayerId() const { return PlayerId; }

	/** Local copy of server/levels.py, used before the session starts and when offline. */
	static FTempoDifficulty LocalDifficulty(int32 Level);

private:
	FTempoDifficulty Current = LocalDifficulty(3);
	FString SessionId;
	FString PlayerId;
	int32 WaveNo = 0;
	int32 DeathStreak = 0;

	// per-wave accumulators
	double WaveStart = 0.0;
	int32 Shots = 0;
	int32 Hits = 0;
	float DamageRatio = 0.f;
	TArray<double> PendingSpotted;
	TArray<float> Reactions;
	FVector LastLocation = FVector::ZeroVector;
	bool bHasLastLocation = false;
	double DistanceCm = 0.0;
	double CoverSeconds = 0.0;
	double TrackedSeconds = 0.0;
	TArray<TSharedPtr<FJsonValue>> Deaths;
	TMap<FString, float> DamageByEnemy;
	int32 Headshots = 0;
	double FirstDamageTime = -1.0;

	double Now() const;
	void ResetWave();
	void PostJson(const FString& Path, const TSharedRef<FJsonObject>& Body,
	              TFunction<void(TSharedPtr<FJsonObject>)> OnOk, TFunction<void()> OnFail,
	              const FString& Verb = TEXT("POST"));
	void ApplyOffline(bool bSurvived, float DamageTaken);
	static FTempoDifficulty ParseParams(const TSharedPtr<FJsonObject>& Params, int32 Level);
};

