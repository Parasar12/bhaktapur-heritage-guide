// Says a translation aloud, by itself and again when its button is tapped.
//
// data.sound is a WAV file from Python. Without one, the phone reads the text itself if it has a voice for
// the language. If it hasn't, we ask Python for the AI's voice (the "needs_ai" trigger).
//
// Phones only allow sound after a tap. So every tap on the page (such as the one that stops a recording)
// also "unlocks" the sound, and the translation can play a few seconds later without another tap.

// One speaker for the whole page, also when Streamlit loads this file again
const speaker = (window.guideSpeaker ??= { context: null, source: null, primed: false, started: new Set() });

// Languages that phones also know by another code
const OTHER_CODES = { no: "nb", fil: "tl", he: "iw", id: "in" };

function findVoice(code) {
    const voices = window.speechSynthesis ? window.speechSynthesis.getVoices() : [];
    const tag = (voice) => voice.lang.replace("_", "-").toLowerCase();
    if (code.startsWith("zh")) {
        const places = code === "zh" ? ["zh-cn", "cmn-cn", "cmn-hans"] : ["zh-tw", "cmn-tw", "cmn-hant"];
        return voices.find((voice) => places.some((place) => tag(voice).startsWith(place)));
    }
    return voices.find((voice) => [code, OTHER_CODES[code]].includes(tag(voice).split("-")[0]));
}

const wait = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));

// On an iPhone, "playback" is heard even when the phone is on silent, but it also turns the microphone off
function useSoundFor(type) {
    if (navigator.audioSession) navigator.audioSession.type = type;
}

function stop() {
    if (speaker.source) {
        speaker.source.onended = null;
        speaker.source.stop();
        speaker.source = null;
    }
    if (window.speechSynthesis) window.speechSynthesis.cancel();
    useSoundFor("auto");
}

function unlock(event) {
    if (event.target.closest?.('[data-testid="stAudioInput"]')) stop();  // or the microphone would hear it
    speaker.context ??= new AudioContext();
    speaker.context.resume();
    if (!speaker.primed && window.speechSynthesis) {
        speaker.primed = true;
        const nothing = new SpeechSynthesisUtterance(" ");
        nothing.volume = 0;
        window.speechSynthesis.speak(nothing);
    }
}

if (!speaker.listening) {
    speaker.listening = true;
    document.addEventListener("click", unlock, true);
}

// Both ways of speaking return "playing", "blocked" (the phone wants a tap first) or "failed"
async function playSound(sound) {
    stop();
    speaker.context ??= new AudioContext();
    const context = speaker.context;
    useSoundFor("playback");
    const bytes = Uint8Array.from(atob(sound), (letter) => letter.charCodeAt(0));
    let buffer;
    try {
        buffer = await context.decodeAudioData(bytes.buffer);
    } catch {
        useSoundFor("auto");
        return "failed";
    }
    if (context.state !== "running") await Promise.race([context.resume().catch(() => {}), wait(800)]);
    if (context.state !== "running") {
        useSoundFor("auto");
        return "blocked";
    }
    const source = context.createBufferSource();
    source.buffer = buffer;
    source.connect(context.destination);
    source.onended = stop;
    source.start();
    speaker.source = source;
    return "playing";
}

async function speakWithPhone(text, code) {
    if (window.speechSynthesis && !window.speechSynthesis.getVoices().length) await wait(600);  // still loading
    const voice = findVoice(code);
    if (!voice) return "failed";
    stop();
    const speech = new SpeechSynthesisUtterance(text);
    speech.voice = voice;
    speech.lang = voice.lang;
    speech.rate = 0.9;
    const result = await new Promise((resolve) => {
        speech.onstart = () => resolve("playing");
        speech.onend = () => resolve("playing");
        speech.onerror = (event) => {
            if (event.error === "not-allowed") resolve("blocked");
            // "interrupted" and "canceled" only mean that something else is being said now
            else resolve(["interrupted", "canceled"].includes(event.error) ? "playing" : "failed");
        };
        window.speechSynthesis.speak(speech);
        wait(3000).then(() => resolve("blocked"));  // some phones refuse without saying so
    });
    if (result === "blocked") window.speechSynthesis.cancel();
    return result;
}

export default function ({ parentElement, data, setTriggerValue }) {
    const button = parentElement.querySelector("button");
    button.disabled = !data.text;
    button.querySelector(".label").textContent = data.label;
    findVoice("");  // some browsers only start loading their voices when asked

    async function say(tapped) {
        let result = data.sound ? await playSound(data.sound) : await speakWithPhone(data.text, data.code);
        if (!data.sound && (result === "failed" || (result === "blocked" && tapped))) {
            setTriggerValue("needs_ai", true);
            return;
        }
        button.classList.toggle("tap-me", result === "blocked");
    }
    button.onclick = () => say(true);

    // By itself: once for each translation, and once more when the AI's voice for it has arrived
    const turn = `${data.id} ${data.sound ? "sound" : "phone"}`;
    if (data.text && !speaker.started.has(turn) && !(data.sound && speaker.started.has(`${data.id} done`))) {
        speaker.started.add(turn);
        if (data.sound) speaker.started.add(`${data.id} done`);
        button.classList.remove("tap-me");
        button.scrollIntoView({ block: "nearest", behavior: "smooth" });
        say(false);
    }

    return () => setTimeout(() => {
        if (!parentElement.host.isConnected) stop();  // the visitor left this page
    });
}
