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
            Populate(Cameras, state["cameras"]?.AsArray());
            PopulateCombo(MicrophoneSelector, state["microphones"]?.AsArray());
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
    private async void Rewind_Click(object sender, RoutedEventArgs e) => await SendAsync("rewind");
    private async void Refresh_Click(object sender, RoutedEventArgs e) => await RefreshAsync();

    private async void Preview_Changed(object sender, Microsoft.UI.Xaml.Controls.SelectionChangedEventArgs e)
    {
        if (BackgroundMode.SelectedItem is not ComboBoxItem mode ||
            Resolution.SelectedItem is not ComboBoxItem resolution) return;
        await SendAsync("set_preview", new JsonObject {
            ["preview_background_mode"] = mode.Tag?.ToString(),
            ["preview_resolution"] = resolution.Tag?.ToString(),
        });
    }
}
