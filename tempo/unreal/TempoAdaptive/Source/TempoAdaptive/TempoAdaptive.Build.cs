using UnrealBuildTool;

public class TempoAdaptive : ModuleRules
{
	public TempoAdaptive(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "HTTP", "Json" });
		PrivateDependencyModuleNames.AddRange(new string[] { "JsonUtilities" });
	}
}

