# TalkPrompter speech-highlighting analysis

TalkPrompter uses a streaming pipeline rather than matching each recognition
callback as an isolated phrase:

1. `MicrophoneCapture` opens WASAPI shared-mode audio in a short (20 ms)
   buffer. It mixes channels to mono, converts samples to PCM16, and resamples
   to the Vosk model rate (normally 16 kHz). A WaveIn implementation is kept as
   a fallback when WASAPI cannot be opened.
2. `VoskSpeechEngine` sends both partial and final JSON hypotheses. A partial
   hypothesis is the complete current utterance, not a delta, so corrections
   from Vosk are preserved. The engine can pass a bounded vocabulary grammar
   made from the script (plus `[unk]` and filler words) to reduce recognition
   ambiguity.
3. `ScriptMatcher` keeps an anchored script position and a short hypothesis
   tail. It first tries the next expected words, then searches a forward window
   with normalized Levenshtein similarity. It pauses on misses, enters Lost
   after repeated misses, and performs a wider forward reacquisition. Manual
   navigation moves the anchor so speech cannot jump back unexpectedly.
4. The view model coalesces recognition updates onto the UI dispatcher. This
   prevents a fast microphone callback stream from queuing stale UI work.

The Python application already resamples PortAudio input to the selected Vosk
rate, but it previously emitted only newly discovered words and used a
stateless alignment window. That discarded partial revisions and made speech
highlighting appear unreliable. It now emits complete hypotheses, builds a
script grammar for ordinary listening (bounded to 1,200 vocabulary words), and
uses `RealtimeScriptMatcher` for anchored tracking, pause/lost states,
reacquisition, and manual-seek synchronization.

The new regression tests cover repeated partial hypotheses and forward
reacquisition after missed speech. Hardware, model files, and microphone
capture remain integration concerns and should be tested on a Windows machine
with a complete Vosk model installed.
