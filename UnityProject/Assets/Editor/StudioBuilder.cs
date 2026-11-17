using UnityEngine;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine.SceneManagement;
using System.IO;
public static class StudioBuilder {
 public static void Build() {
  var scene=EditorSceneManager.NewScene(NewSceneSetup.EmptyScene,NewSceneMode.Single);
  new GameObject("Bestiary Studio").AddComponent<Studio>();
  Directory.CreateDirectory("Assets/Scenes");
  EditorSceneManager.SaveScene(scene,"Assets/Scenes/Studio.unity");
  PlayerSettings.companyName="MYR5"; PlayerSettings.productName="Bestiary Studio";
  PlayerSettings.runInBackground=true; PlayerSettings.defaultScreenWidth=1400; PlayerSettings.defaultScreenHeight=900;
  PlayerSettings.fullScreenMode=FullScreenMode.Windowed;
  var report=BuildPipeline.BuildPlayer(new[]{"Assets/Scenes/Studio.unity"},"../build/BestiaryStudio.exe",BuildTarget.StandaloneWindows64,BuildOptions.None);
  if(report.summary.result != UnityEditor.Build.Reporting.BuildResult.Succeeded) throw new System.Exception("Unity player build failed: "+report.summary.result);
 }
}

