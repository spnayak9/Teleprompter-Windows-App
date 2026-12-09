using System.Net.Http.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Microsoft.UI;
using Microsoft.UI.Dispatching;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Documents;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Storage.Pickers;
using WinRT.Interop;

namespace Teleprompter.WinUI;

public sealed partial class MainWindow : Window
{
    private readonly HttpClient _http = new() { BaseAddress = new Uri("http://127.0.0.1:8765") };
    private readonly DispatcherQueueTimer _stateTimer;
    private bool _loadingState;

    public MainWindow()
    {
        InitializeComponent();
        Title = "AI Teleprompter";
        _stateTimer = DispatcherQueue.GetForCurrentThread().CreateTimer();
        _stateTimer.Interval = TimeSpan.FromSeconds(1);
        _stateTimer.Tick += async (_, _) => await RefreshAsync();
        _stateTimer.Start();
        _ = RefreshAsync();
    }

    private async Task RefreshAsync()
    {
        try
        {
            var state = await _http.GetFromJsonAsync<JsonObject>("/state") ?? throw new InvalidOperationException("Empty state response");
            ConnectionDot.Fill = new SolidColorBrush(Colors.LimeGreen);
            ConnectionText.Text = "Connected to Python";
            var status = state["status"]?.ToString() ?? "ready";
            StatusText.Text = $"Status: {status} | Backend: {state["backend_label"]?.ToString() ?? "unknown"}";
            RecordButton.Content = status == "recording" ? "Stop recording" : "Record";
            _loadingState = true;
            Populate(Cameras, state["cameras"]?.AsArray());
            PopulateCameraCombo(PreviewCamera, state["cameras"]?.AsArray());
            PopulateCombo(MicrophoneSelector, state["microphones"]?.AsArray());
            RenderScript(state["script_text"]?.ToString() ?? "", state["script_tokens"]?.AsArray(), state["highlight_index"]?.GetValue<int>() ?? -1);
            var outputs = state["recording_files"]?.AsArray();
            RecordingFiles.Text = outputs is null || outputs.Count == 0
                ? "No recording outputs"
                : string.Join(" | ", outputs.Select(item => $"{item?["name"]} ({item?["size"]})"));
            var settings = state["settings"] as JsonObject;
            BackgroundMode.SelectedIndex = settings?["preview_background_mode"]?.ToString() == "camera" ? 1 : 0;
            var cameraPreview = settings?["preview_background_mode"]?.ToString() == "camera";
            PreviewImage.Visibility = cameraPreview ? Visibility.Visible : Visibility.Collapsed;
            if (cameraPreview) PreviewImage.Source = new BitmapImage(new Uri($"http://127.0.0.1:8765/preview.jpg?t={DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()}"));
            SelectByTag(Resolution, settings?["preview_resolution"]?.ToString());
            SelectByTag(PreviewCamera, settings?["preview_video_device"]?.ToString());
            SelectByTag(Transform, settings?["camera_transform"]?.ToString());
            SelectByTag(SampleRate, settings?["speech_sample_rate"]?.ToString());
            SelectByTag(InputMode, settings?["input_mode"]?.ToString());
            ProjectDirectory.Text = settings?["output_dir"]?.ToString() ?? "Choose a project folder";
            SelectByContent(FontSelector, settings?["font_family"]?.ToString());
            if (double.TryParse(settings?["font_size"]?.ToString(), out var size)) FontSize.Value = size;
            TextColor.Text = settings?["text_color"]?.ToString() ?? "#FFFFFF";
            HighlightColor.Text = settings?["highlight_color"]?.ToString() ?? "#FFD166";
            if (double.TryParse(settings?["scroll_speed"]?.ToString(), out var speed)) ScrollSpeed.Value = speed;
            BoldText.IsChecked = settings?["bold"]?.GetValue<bool>() ?? false;
            ItalicText.IsChecked = settings?["italic"]?.GetValue<bool>() ?? false;
            UnderlineText.IsChecked = settings?["underline"]?.GetValue<bool>() ?? false;
            var profile = state["model_profile"] as JsonObject;
            var rate = profile?["sample_rate"]?.ToString() ?? "unknown";
            var sizeMb = profile?["size_mb"]?.ToString() ?? "0";
            var grammar = profile?["runtime_grammar"]?.GetValue<bool>() == true ? "script grammar enabled" : "full-model decoding";
            ModelGuidance.Message = profile?["exists"]?.GetValue<bool>() == true
                ? $"Input: {rate} Hz PCM16 mono | {sizeMb} MB | {grammar}. Capture at the model rate when supported; punctuation and line breaks are normalized by the app."
                : "Vosk model not found. Choose a valid model directory before starting listening.";
            _loadingState = false;
        }
        catch (Exception ex)
        {
            _loadingState = false;
            ConnectionDot.Fill = new SolidColorBrush(Colors.OrangeRed);
            ConnectionText.Text = "Python bridge unavailable";
            StatusText.Text = ex.Message;
        }
    }

    private static void Populate(ListView target, JsonArray? items)
    {
        target.Items.Clear();
        if (items is null) return;
        foreach (var item in items)
        {
            var obj = item as JsonObject;
            target.Items.Add(new ListViewItem { Content = obj?["name"]?.ToString() ?? "Unnamed device", Tag = obj?["id"]?.ToString() });
        }
    }

    private void RenderScript(string text, JsonArray? tokens, int highlightIndex)
    {
        ScriptPreview.Inlines.Clear();
        if (tokens is null || tokens.Count == 0)
        {
            ScriptPreview.Text = text;
            return;
        }

        var cursor = 0;
        foreach (var item in tokens)
        {
            var obj = item as JsonObject;
            var tokenText = obj?["text"]?.ToString() ?? "";
            if (tokenText.Length == 0) continue;
            var position = text.IndexOf(tokenText, cursor, StringComparison.OrdinalIgnoreCase);
            if (position < cursor) continue;
            if (position > cursor) ScriptPreview.Inlines.Add(new Run { Text = text[cursor..position] });
            var index = obj?["index"]?.GetValue<int>() ?? -1;
            var run = new Run { Text = text[position..(position + tokenText.Length)] };
            if (index == highlightIndex)
            {
                run.Foreground = new SolidColorBrush(Colors.Gold);
                run.FontWeight = Microsoft.UI.Text.FontWeights.Bold;
            }
            ScriptPreview.Inlines.Add(run);
            cursor = position + tokenText.Length;
        }
        if (cursor < text.Length) ScriptPreview.Inlines.Add(new Run { Text = text[cursor..] });
    }

    private static void PopulateCombo(ComboBox target, JsonArray? items)
    {
        target.Items.Clear();
        if (items is null) return;
        foreach (var item in items)
        {
            var obj = item as JsonObject;
            var comboItem = new ComboBoxItem { Content = obj?["name"]?.ToString() ?? "Unnamed device", Tag = obj?["id"]?.ToString() };
            target.Items.Add(comboItem);
        }
        if (target.Items.Count > 0) target.SelectedIndex = 0;
    }

    private static void PopulateCameraCombo(ComboBox target, JsonArray? items)
    {
        var selected = target.SelectedValue?.ToString();
        target.Items.Clear();
        if (items is null) return;
        foreach (var item in items)
        {
            var obj = item as JsonObject;
            target.Items.Add(new ComboBoxItem { Content = obj?["name"]?.ToString() ?? "Unnamed camera", Tag = obj?["id"]?.ToString() });
        }
        if (target.Items.Count > 0) target.SelectedIndex = 0;
    }

    private async Task SendAsync(string name, JsonObject? args = null)
    {
        try
        {
            using var response = await _http.PostAsJsonAsync("/command", new { name, args = args ?? new JsonObject() });
            if (!response.IsSuccessStatusCode) StatusText.Text = await response.Content.ReadAsStringAsync();
            await RefreshAsync();
        }
        catch (Exception ex) { StatusText.Text = ex.Message; }
    }

    private async void Start_Click(object sender, RoutedEventArgs e) => await SendAsync("start_listening");
    private async void Stop_Click(object sender, RoutedEventArgs e) => await SendAsync("stop_listening");
    private async void Record_Click(object sender, RoutedEventArgs e) => await SendAsync(RecordButton.Content?.ToString() == "Stop recording" ? "stop_recording" : "start_recording");
    private async void Rewind_Click(object sender, RoutedEventArgs e) => await SendAsync("rewind");
    private async void Refresh_Click(object sender, RoutedEventArgs e) => await RefreshAsync();
    private async void RefreshDevices_Click(object sender, RoutedEventArgs e) => await SendAsync("refresh_devices");

    private async void ViewSettings_Click(object sender, RoutedEventArgs e)
    {
        await new ContentDialog { Title = "View settings", Content = "Settings are synchronized with the Python service. Use the dashboard controls to apply changes.", CloseButtonText = "OK", XamlRoot = Content.XamlRoot }.ShowAsync();
    }

    private async void Configure_Click(object sender, RoutedEventArgs e)
    {
        var mode = new ComboBox { Header = "Recording mode", ItemsSource = new[] { "srt only", "audio only", "video only", "audio + srt", "video + srt", "audio + video", "audio + video + srt" }, SelectedIndex = 6 };
        var dialog = new ContentDialog { Title = "Recording configuration", Content = mode, PrimaryButtonText = "Apply", CloseButtonText = "Cancel", XamlRoot = Content.XamlRoot };
        if (await dialog.ShowAsync() == ContentDialogResult.Primary && mode.SelectedItem is string selected)
            await SendAsync("set_settings", new JsonObject { ["recording_mode"] = selected });
    }

    private async void ApplySettings_Click(object sender, RoutedEventArgs e)
    {
        await SendAsync("set_settings", new JsonObject {
            ["font_family"] = (FontSelector.SelectedItem as ComboBoxItem)?.Content?.ToString() ?? "Arial",
            ["font_size"] = (int)FontSize.Value, ["text_color"] = TextColor.Text,
            ["highlight_color"] = HighlightColor.Text, ["scroll_speed"] = (int)ScrollSpeed.Value,
            ["bold"] = BoldText.IsChecked == true, ["italic"] = ItalicText.IsChecked == true,
            ["underline"] = UnderlineText.IsChecked == true,
        });
    }

    private async void SelectProject_Click(object sender, RoutedEventArgs e)
    {
        var picker = new FolderPicker();
        picker.FileTypeFilter.Add("*");
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        var folder = await picker.PickSingleFolderAsync();
        if (folder is not null) await SendAsync("set_settings", new JsonObject { ["output_dir"] = folder.Path });
    }

    private async void OpenScript_Click(object sender, RoutedEventArgs e)
    {
        var picker = new FileOpenPicker();
        foreach (var extension in new[] { ".txt", ".md", ".markdown", ".html", ".htm" }) picker.FileTypeFilter.Add(extension);
        InitializeWithWindow.Initialize(picker, WindowNative.GetWindowHandle(this));
        var file = await picker.PickSingleFileAsync();
        if (file is null) return;
        var mode = Path.GetExtension(file.Path).ToLowerInvariant() switch { ".md" or ".markdown" => "markdown", ".html" or ".htm" => "html", _ => "plain" };
        await SendAsync("load_script", new JsonObject { ["path"] = file.Path, ["input_mode"] = mode });
    }

    private async void InputMode_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (!_loadingState && InputMode.SelectedItem is ComboBoxItem item) await SendAsync("set_settings", new JsonObject { ["input_mode"] = item.Tag?.ToString() ?? "" });
    }

    private async void Camera_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (!_loadingState && Cameras.SelectedItem is ListViewItem item) await SendAsync("set_preview", new JsonObject { ["preview_video_device"] = item.Tag?.ToString() ?? "" });
    }

    private async void Preview_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (_loadingState || BackgroundMode.SelectedItem is not ComboBoxItem mode || Resolution.SelectedItem is not ComboBoxItem resolution) return;
        await SendAsync("set_preview", new JsonObject { ["preview_background_mode"] = mode.Tag?.ToString(), ["preview_resolution"] = resolution.Tag?.ToString() });
    }

    private async void PreviewCamera_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (!_loadingState && PreviewCamera.SelectedItem is ComboBoxItem item)
            await SendAsync("set_preview", new JsonObject { ["preview_video_device"] = item.Tag?.ToString() ?? "" });
    }

    private async void Transform_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (!_loadingState && Transform.SelectedItem is ComboBoxItem item)
            await SendAsync("set_preview", new JsonObject { ["camera_transform"] = item.Tag?.ToString() ?? "none" });
    }

    private async void Microphone_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (!_loadingState && MicrophoneSelector.SelectedItem is ComboBoxItem item && int.TryParse(item.Tag?.ToString(), out var index)) await SendAsync("set_settings", new JsonObject { ["highlight_microphone_index"] = index });
    }

    private async void SampleRate_Changed(object sender, SelectionChangedEventArgs e)
    {
        if (!_loadingState && SampleRate.SelectedItem is ComboBoxItem item && int.TryParse(item.Tag?.ToString(), out var rate)) await SendAsync("set_settings", new JsonObject { ["speech_sample_rate"] = rate });
    }

    private async void EditScript_Click(object sender, RoutedEventArgs e)
    {
        var editor = new TextBox { AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, MinHeight = 300, Text = ScriptPreview.Text };
        var undo = new Stack<string>(); var redo = new Stack<string>();
        var count = new TextBlock { Opacity = 0.75 };
        void UpdateCount() => count.Text = $"{editor.Text.Length} characters | {editor.Text.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries).Length} words";
        void Transform(Func<string, string> operation) { var next = operation(editor.Text); if (next == editor.Text) return; undo.Push(editor.Text); redo.Clear(); editor.Text = next; UpdateCount(); }
        var toolbar = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
        var undoButton = new Button { Content = "Undo" }; var redoButton = new Button { Content = "Redo" };
        undoButton.Click += (_, _) => { if (undo.Count > 0) { redo.Push(editor.Text); editor.Text = undo.Pop(); UpdateCount(); } };
        redoButton.Click += (_, _) => { if (redo.Count > 0) { undo.Push(editor.Text); editor.Text = redo.Pop(); UpdateCount(); } };
        toolbar.Children.Add(undoButton); toolbar.Children.Add(redoButton);
        foreach (var button in new[] { new Button { Content = "Remove special characters" }, new Button { Content = "Remove line breaks" }, new Button { Content = "Lowercase" }, new Button { Content = "Clear" } }) toolbar.Children.Add(button);
        ((Button)toolbar.Children[2]).Click += (_, _) => Transform(text => Regex.Replace(Regex.Replace(text, @"[^\w\s]|_", " "), @"[^\S\r\n]+", " "));
        ((Button)toolbar.Children[3]).Click += (_, _) => Transform(text => Regex.Replace(text, @"\s+", " ").Trim());
        ((Button)toolbar.Children[4]).Click += (_, _) => Transform(text => text.ToLowerInvariant());
        ((Button)toolbar.Children[5]).Click += (_, _) => Transform(_ => "");
        var content = new StackPanel { Spacing = 8 }; content.Children.Add(new TextBlock { Text = "Paste or type your script below:" }); content.Children.Add(editor); content.Children.Add(toolbar); content.Children.Add(count); UpdateCount();
        var dialog = new ContentDialog { Title = "Edit script", Content = content, PrimaryButtonText = "Apply", CloseButtonText = "Cancel", XamlRoot = Content.XamlRoot };
        if (await dialog.ShowAsync() == ContentDialogResult.Primary) await SendAsync("update_script", new JsonObject { ["text"] = editor.Text });
    }

    private static void SelectByTag(ComboBox target, string? tag)
    {
        if (string.IsNullOrWhiteSpace(tag)) return;
        for (var i = 0; i < target.Items.Count; i++) if ((target.Items[i] as ComboBoxItem)?.Tag?.ToString() == tag) { target.SelectedIndex = i; return; }
    }

    private static void SelectByContent(ComboBox target, string? value)
    {
        if (string.IsNullOrWhiteSpace(value)) return;
        for (var i = 0; i < target.Items.Count; i++) if ((target.Items[i] as ComboBoxItem)?.Content?.ToString() == value) { target.SelectedIndex = i; return; }
    }
}
