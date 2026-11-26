using UnityEngine;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine.SceneManagement;
using System.IO;
public static class StudioBuilder {
  public static void Build() {
   StudioPart2Checks.Verify();
   StudioPhase2CameraChecks.Verify();
   StudioWorldSurfaceChecks.Verify();
   StudioStageCompositeChecks.Verify();
   var scene=EditorSceneManager.NewScene(NewSceneSetup.EmptyScene,NewSceneMode.Single);
   new GameObject("Bestiary Studio").AddComponent<Studio>();
   Directory.CreateDirectory("Assets/Scenes");
   EditorSceneManager.SaveScene(scene,"Assets/Scenes/Studio.unity");
   PlayerSettings.companyName="MYR5"; PlayerSettings.productName="Bestiary Studio";
   PlayerSettings.runInBackground=true; PlayerSettings.defaultScreenWidth=1400; PlayerSettings.defaultScreenHeight=900;
   PlayerSettings.fullScreenMode=FullScreenMode.Windowed;
   PlayerSettings.SetUseDefaultGraphicsAPIs(BuildTarget.StandaloneWindows64,false);
   PlayerSettings.SetGraphicsAPIs(BuildTarget.StandaloneWindows64,new[]{UnityEngine.Rendering.GraphicsDeviceType.Direct3D11});
   PlayerSettings.bundleVersion="0.8.0";
   var report=BuildPipeline.BuildPlayer(new[]{"Assets/Scenes/Studio.unity"},"../build/BestiaryStudio.exe",BuildTarget.StandaloneWindows64,BuildOptions.None);
   if(report.summary.result != UnityEditor.Build.Reporting.BuildResult.Succeeded) throw new System.Exception("Unity player build failed: "+report.summary.result);
  }
 }

