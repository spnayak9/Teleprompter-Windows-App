using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json.Nodes;
using Microsoft.UI;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;

namespace Teleprompter.WinUI;

public sealed partial class MainWindow : Window
{
    private readonly HttpClient _http = new() { BaseAddress = new Uri("http://127.0.0.1:8765") };
    private bool _loadingState;

    public MainWindow()
    {
        InitializeComponent();
        Title = "AI Teleprompter";
        _ = RefreshAsync();
    }

    private async Task RefreshAsync()
    {
        try
        {
            var state = await _http.GetFromJsonAsync<JsonObject>("/state");
            if (state is null) throw new InvalidOperationException("Empty state response");
            ConnectionDot.Fill = new SolidColorBrush(Colors.LimeGreen);
            ConnectionText.Text = "Connected to Python";
            StatusText.Text = $"Status: {state["status"]?.ToString() ?? "ready"} · Backend: {state["backend_label"]?.ToString() ?? "unknown"}";
            _loadingState = true;
            Populate(Cameras, state["cameras"]?.AsArray());
            PopulateCombo(MicrophoneSelector, state["microphones"]?.AsArray());
            ScriptPreview.Text = state["script_text"]?.ToString() ?? "";
            var settings = state["settings"] as JsonObject;
            _loadingState = true;
            BackgroundMode.SelectedIndex = settings?["preview_background_mode"]?.ToString() == "camera" ? 1 : 0;
            SelectByTag(Resolution, settings?["preview_resolution"]?.ToString());
            SelectByTag(SampleRate, settings?["speech_sample_rate"]?.ToString());
            _loadingState = false;
        }
        catch (Exception ex)
        {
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
            target.Items.Add((item as JsonObject)?["name"]?.ToString() ?? "Unnamed device");
    }

    private static void PopulateCombo(ComboBox target, JsonArray? items)
    {
        target.Items.Clear();
        if (items is null) return;
        foreach (var item in items)
            target.Items.Add((item as JsonObject)?["name"]?.ToString() ?? "Unnamed device");
        if (target.Items.Count > 0) target.SelectedIndex = 0;
    }

    private async Task SendAsync(string name, JsonObject? args = null)
    {
        try
        {
            await _http.PostAsJsonAsync("/command", new { name, args = args ?? new JsonObject() });
            await RefreshAsync();
        }
        catch (Exception ex) { StatusText.Text = ex.Message; }
    }

    private async void Start_Click(object sender, RoutedEventArgs e) => await SendAsync("start_listening");
    private async void Stop_Click(object sender, RoutedEventArgs e) => await SendAsync("stop_listening");
    private async void Record_Click(object sender, RoutedEventArgs e) => await SendAsync("start_recording");
    private async void Rewind_Click(object sender, RoutedEventArgs e) => await SendAsync("rewind");
    private async void Refresh_Click(object sender, RoutedEventArgs e) => await RefreshAsync();

    private async void Preview_Changed(object sender, Microsoft.UI.Xaml.Controls.SelectionChangedEventArgs e)
    {
        if (_loadingState) return;
        if (BackgroundMode.SelectedItem is not ComboBoxItem mode ||
            Resolution.SelectedItem is not ComboBoxItem resolution) return;
        await SendAsync("set_preview", new JsonObject {
            ["preview_background_mode"] = mode.Tag?.ToString(),
            ["preview_resolution"] = resolution.Tag?.ToString(),
        });
    }

    private static void SelectByTag(ComboBox target, string? tag)
    {
        if (string.IsNullOrWhiteSpace(tag)) return;
        for (var i = 0; i < target.Items.Count; i++)
            if ((target.Items[i] as ComboBoxItem)?.Tag?.ToString() == tag) { target.SelectedIndex = i; return; }
    }

    private async void Microphone_Changed(object sender, Microsoft.UI.Xaml.Controls.SelectionChangedEventArgs e)
    {
        if (_loadingState || MicrophoneSelector.SelectedIndex < 0) return;
        await SendAsync("set_settings", new JsonObject { ["highlight_microphone_index"] = MicrophoneSelector.SelectedIndex });
    }

    private async void SampleRate_Changed(object sender, Microsoft.UI.Xaml.Controls.SelectionChangedEventArgs e)
    {
        if (_loadingState || SampleRate.SelectedItem is not ComboBoxItem item || item.Tag is null) return;
        if (int.TryParse(item.Tag.ToString(), out var rate))
            await SendAsync("set_settings", new JsonObject { ["speech_sample_rate"] = rate });
    }

    private async void EditScript_Click(object sender, RoutedEventArgs e)
    {
        var editor = new TextBox { AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, MinHeight = 300, Text = ScriptPreview.Text };
        var dialog = new ContentDialog { Title = "Edit script", Content = editor, PrimaryButtonText = "Apply", CloseButtonText = "Cancel", XamlRoot = Content.XamlRoot };
        if (await dialog.ShowAsync() == ContentDialogResult.Primary)
            await SendAsync("update_script", new JsonObject { ["text"] = editor.Text });
    }
}
