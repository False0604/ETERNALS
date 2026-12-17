#pragma once

#include "CoreMinimal.h"
#include "TempoAdaptiveTypes.generated.h"

/** Difficulty settings for one wave, as chosen by the Tempo server (server/levels.py). */
USTRUCT(BlueprintType)
struct FTempoDifficulty
{
	GENERATED_BODY()

	/** 1 (easiest) .. 5 (hardest). */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") int32 Level = 3;

	// ---- 3D shooter settings ----
	/** Enemy run speed, Unreal units (cm) per second. Drive CharacterMovement MaxWalkSpeed. */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") float EnemyMoveSpeedCms = 390.f;
	/** Chance an enemy shot hits a standing player (0..1). */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") float EnemyAccuracy = 0.30f;
	/** Share of the player's max health one enemy hit removes (0..1). */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") float DamagePerHit = 0.08f;
	/** Enemies alive at once. */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") int32 MaxAlive = 8;
	/** Seconds an enemy waits after seeing the player before it fires. */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") float ReactionDelayS = 0.6f;
	/** Chance a new enemy flanks instead of pushing straight (0..1). */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") float FlankChance = 0.2f;
	/** Share of spawns that are elites (0..1). */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") float EliteRatio = 0.05f;
	/** Optional wave objective: none, hold_zone, headshots, no_pickups. */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") FString Challenge = TEXT("hold_zone");

	// ---- shared settings (also used by the 2D arena) ----
	/** Seconds between enemy spawns. */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") float SpawnInterval = 1.0f;
	/** Enemy hit points (hits to kill). */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") int32 EnemyHP = 2;
	/** Share of enemies that shoot back (the rest melee / rush). */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") float ShooterRatio = 0.2f;
	/** Health pickups per wave-second. */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") float PickupRate = 0.15f;
};

/** Result of one wave, as judged by the server. */
USTRUCT(BlueprintType)
struct FTempoWaveResult
{
	GENERATED_BODY()

	/** True if the wave kept the player in flow (survived, lost 20..70% health). */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") bool bInFlow = false;
	/** Model belief: chance of flow at levels 1..5. Show it on a debug HUD. */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") TArray<float> Belief;
	/** True if the server was unreachable and the local fallback rule picked the level. */
	UPROPERTY(BlueprintReadOnly, Category = "Tempo") bool bOffline = false;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FTempoSessionStarted, const FTempoDifficulty&, Difficulty);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FTempoDifficultyChanged, const FTempoDifficulty&, Difficulty, const FTempoWaveResult&, Result);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_OneParam(FTempoRequestFailed, const FString&, Error);
