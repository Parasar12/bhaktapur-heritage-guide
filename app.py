import os
import json
import html
import hashlib
import pandas as pd
from places import AREAS, load_places
import rag
import pydeck as pdk
import streamlit as st
from google import genai
from google.genai import types

# ---------- Page setup ----------
st.set_page_config(page_title="Bhaktapur Heritage Guide", page_icon="🛕", layout="centered")

# Models to try, in order. If one is busy, we try the next one.
MODELS = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
]

# Questions shown as buttons when the chat starts
SUGGESTED_QUESTIONS = [
    "How old is Changu Narayan Temple?",
    "I like art and crafts. Where should I go?",
    "I have only 3 hours. Plan my visit.",
    "न्यातपोल मन्दिर कसले बनाएको हो?",
]

# Languages a tourist can choose in the translator.
# Left: what the visitor sees. Right: the name we give the AI.
TOURIST_LANGUAGES = {
    "中文 (Chinese)": "Simplified Chinese",
    "English": "English",
    "हिन्दी (Hindi)": "Hindi",
    "日本語 (Japanese)": "Japanese",
    "한국어 (Korean)": "Korean",
    "ไทย (Thai)": "Thai",
    "Français (French)": "French",
    "Deutsch (German)": "German",
    "Español (Spanish)": "Spanish",
}


# ---------- Load the data (only once, then remembered) ----------
@st.cache_data
def load_knowledge():
    knowledge = ""
    places = []
    for filename in sorted(os.listdir("data")):
        if filename.endswith(".txt"):
            with open("data/" + filename, encoding="utf-8") as f:
                text = f.read()
            knowledge += text + "\n\n"
            # The first line of each file is "Place: <name>"
            places.append(text.split("\n")[0].replace("Place: ", ""))
    return knowledge, places


@st.cache_resource
def get_client():
    # Give up on a model if it doesn't answer within 30 seconds
    return genai.Client(http_options=types.HttpOptions(timeout=30000))


knowledge, places = load_knowledge()
client = get_client()


# ---------- Remember things while the page is open ----------
if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant",
         "content": "Namaste! 🙏 I'm your Bhaktapur heritage guide. "
                    "Ask me anything, or tap a question below to start."}
    ]


def ask(question):
    """Save a question so it gets answered on this run of the page."""
    st.session_state.pending_question = question
    st.session_state.mode = "🛕 Heritage guide"


# ---------- Features (modes) ----------
MODE_INFO = [
    ("guide", "🛕 Heritage guide", "Chat with your AI guide"),
    ("photo", "📸 What is this?", "Identify a place from a photo"),
    ("talk", "🗣️ Talk to locals", "Translate a conversation"),
]

if "mode" not in st.session_state:
    st.session_state.mode = "🛕 Heritage guide"


def set_mode(new_mode):
    st.session_state.mode = new_mode


# Make the feature buttons large, like cards
st.markdown("""
<style>
[class*="st-key-mode_"] button {
    min-height: 80px;
    border-radius: 14px;
}
[class*="st-key-mode_"] button p {
    font-size: 18px;
    font-weight: 600;
}
</style>
""", unsafe_allow_html=True)


# ---------- Sidebar ----------
@st.cache_data
def load_place_info():
    return load_places()


place_info = load_place_info()

with st.sidebar:
    st.header("📍 Explore a place")
    st.caption("Tap a place to learn about it")
    for area in AREAS:
        names = [place["name"] for place in place_info if place["area"] == area]
        # Only the first group starts open, so the list stays short
        with st.expander(f"{area} ({len(names)})", expanded=area == AREAS[0]):
            for name in names:
                st.button(name, key="place_" + name, use_container_width=True,
                          on_click=ask, args=(f"Tell me about {name}.",))

    st.divider()
    if st.button("🔄 Start a new chat", use_container_width=True):
        st.session_state.messages = st.session_state.messages[:1]
        st.rerun()

    st.divider()
    st.caption("Answers come only from verified sources (UNESCO, Wikipedia, "
               "travel guides). Fees and timings can change, so please confirm on site.")
    st.caption("Built by Parasar Neupane · Changu Narayan, Bhaktapur")


# ---------- Header ----------
st.title("🛕 Bhaktapur Heritage Guide")
st.markdown("Your AI tour guide to Bhaktapur's temples, squares and crafts. "
            "**Ask in any language.**")

col1, col2, col3 = st.columns(3)
col1.metric("Heritage places", len(places))
col2.metric("UNESCO sites", 2)
col3.metric("Languages", "Any")

# The three features, as big cards
feature_columns = st.columns(3)
for column, (slug, label, description) in zip(feature_columns, MODE_INFO):
    with column:
        is_active = st.session_state.mode == label
        st.button(label, key="mode_" + slug, use_container_width=True,
                  type="primary" if is_active else "secondary",
                  on_click=set_mode, args=(label,))
        st.markdown(f"<p style='text-align:center; font-size:13px; opacity:0.75;'>{description}</p>",
                    unsafe_allow_html=True)

st.divider()
mode = st.session_state.mode


# =====================================================================
# MODE 1: HERITAGE GUIDE (chat)
# =====================================================================
@st.cache_resource
def load_search_index(index_version):
    """The passages and their embeddings (None if index/embeddings.npz is missing or out of date).

    index_version is the time the index file last changed, so a new index is loaded right away.
    """
    passages = rag.load_passages()
    return passages, rag.load_vectors(passages)


def recent_conversation():
    # Include the last few messages so the guide understands follow-up questions
    history = ""
    for message in st.session_state.messages[-6:]:
        speaker = "Visitor" if message["role"] == "user" else "Guide"
        history += f"{speaker}: {rag.remove_citations(message['content'])}\n"
    return history


def prepare_question(question):
    """Return the prompt, and the passages it uses (None if the whole knowledge base is sent)."""
    index_version = os.path.getmtime(rag.INDEX_FILE) if os.path.exists(rag.INDEX_FILE) else None
    passages, vectors = load_search_index(index_version)
    if vectors is not None:
        earlier_questions = [m["content"] for m in st.session_state.messages if m["role"] == "user"]
        previous_question = earlier_questions[-1] if earlier_questions else None
        try:
            found = rag.find_passages(client, question, previous_question, passages, vectors)
            return rag.build_prompt(question, recent_conversation(), found, passages), found
        except Exception:
            pass  # the search is not available right now, so send everything instead
    return rag.build_full_prompt(question, recent_conversation(), knowledge), None


def show_sources(answer, found):
    """Under an answer: the sources it cites, and the passages the search found."""
    cited = rag.cited_passages(answer, found)
    if cited:
        lines = []
        for number, passage in cited.items():
            links = ", ".join(f"[{name}]({url})" for name, url in passage["sources"])
            lines.append(f"**[{number}]** {passage['place']}: {links}")
        st.caption("📚 Sources  \n" + "  \n".join(lines))
    with st.expander("🔎 How I found this"):
        st.caption(f"The search picked these {len(found)} passages, best match first. "
                   "Only these, and a short list of all the places, were given to the AI.")
        for number, passage in enumerate(found, start=1):
            used = " ✅ used in the answer" if number in cited else ""
            st.markdown(f"**[{number}] {passage['place']}**{used}")
            st.text(passage["text"])


def stream_answer(prompt):
    """Yield the answer piece by piece, trying backup models if one is busy."""
    for model_name in MODELS:
        started = False
        try:
            stream = client.models.generate_content_stream(model=model_name, contents=prompt)
            for chunk in stream:
                if chunk.text:
                    started = True
                    yield chunk.text
            return  # finished successfully
        except Exception:
            if started:
                return  # we already showed part of an answer, so stop here
            continue  # this model is busy, try the next one
    yield "Sorry, I couldn't reach the AI right now. Please try again in a minute."


if mode == "🛕 Heritage guide":
    with st.expander("🗺️ Map of the places"):
        map_data = pd.DataFrame(
            [{"name": place["name"], "lat": place["position"][0], "lon": place["position"][1]}
             for place in place_info if place["position"]]
        )
        st.pydeck_chart(pdk.Deck(
            map_style=None,  # follow the app's light or dark theme
            initial_view_state=pdk.ViewState(latitude=27.68, longitude=85.45, zoom=11),
            layers=[pdk.Layer("ScatterplotLayer", map_data, get_position="[lon, lat]",
                              get_fill_color=[166, 58, 43, 200], get_radius=30,
                              radius_min_pixels=6, radius_max_pixels=14, pickable=True)],
            tooltip={"text": "{name}"},
        ))
        not_on_map = [place["name"] for place in place_info if not place["position"]]
        st.caption("Tap a dot to see its name, and zoom in for the old city. Locations are approximate."
                   + (" Not on the map yet: " + ", ".join(not_on_map) + "." if not_on_map else ""))

    # Show the conversation so far
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message.get("found"):
                show_sources(message["content"], message["found"])

    # Suggested question buttons, shown only at the start
    if len(st.session_state.messages) == 1:
        st.write("**Try asking:**")
        columns = st.columns(2)
        for i, suggestion in enumerate(SUGGESTED_QUESTIONS):
            columns[i % 2].button(suggestion, key=f"suggest_{i}", use_container_width=True,
                                  on_click=ask, args=(suggestion,))

    # A question can come from the chat box OR from a button
    typed_question = st.chat_input("Ask about Bhaktapur's heritage...")
    question = typed_question or st.session_state.pop("pending_question", None)

    if question:
        prompt, found = prepare_question(question)

        st.session_state.messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        with st.chat_message("assistant"):
            answer = st.write_stream(stream_answer(prompt))

        st.session_state.messages.append({"role": "assistant", "content": answer, "found": found})
        st.rerun()


# =====================================================================
# MODE 2: TALK TO LOCALS (two-way translator)
# =====================================================================
def translate(text, target_language):
    """Translate text and return (translation, pronunciation), or None if the AI is unavailable."""
    prompt = f"""Translate the text below into {target_language}.
It is part of a conversation between a tourist and a local person in Bhaktapur, Nepal,
for example a shopkeeper, taxi driver or temple caretaker.
Keep the translation natural, polite and simple, the way people really speak.

Return JSON with exactly two keys:
"translation": the translation, written in the normal script of {target_language}
"pronunciation": how to say the translation out loud, written in English letters

TEXT: {text}"""

    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            data = json.loads(response.text)
            return data.get("translation", ""), data.get("pronunciation", "")
        except Exception:
            continue  # this model is busy (or gave a bad reply), try the next one
    return None


def show_big(translation, pronunciation, flag):
    """Show a translation in large text so the other person can read it easily."""
    st.markdown(
        f"""<div style="font-size:30px; line-height:1.4; padding:18px 22px;
        background:#F3E6D3; border-left:6px solid #A63A2B; border-radius:12px;">
        {flag} {html.escape(translation)}</div>""",
        unsafe_allow_html=True,
    )
    if pronunciation:
        st.caption("🔊 Say it like this: " + pronunciation)


if mode == "🗣️ Talk to locals":
    st.subheader("🗣️ Talk to locals")
    st.write("Chat with shopkeepers, drivers and temple caretakers, even if you don't share a language. "
             "Type, then **show your screen** to the other person.")

    language_label = st.selectbox("Your language", list(TOURIST_LANGUAGES.keys()))
    tourist_language = TOURIST_LANGUAGES[language_label]

    # ----- Tourist -> Local -----
    st.markdown("#### 1️⃣ You say")
    tourist_text = st.text_area(f"Type in {tourist_language}", key="tourist_text",
                                placeholder="e.g. 这个多少钱？  /  How much is this?")
    if st.button("Translate to Nepali 🇳🇵", type="primary", use_container_width=True):
        if tourist_text.strip():
            with st.spinner("Translating..."):
                result = translate(tourist_text, "Nepali")
            st.session_state.to_local = result if result else ("error", "")
        else:
            st.warning("Please type something first.")

    if "to_local" in st.session_state:
        translation, pronunciation = st.session_state.to_local
        if translation == "error":
            st.error("Sorry, I couldn't reach the AI right now. Please try again in a minute.")
        else:
            st.write("**Show this to the local person:**")
            show_big(translation, pronunciation, "🇳🇵")

    st.divider()

    # ----- Local -> Tourist -----
    st.markdown("#### 2️⃣ They reply")
    local_text = st.text_area("स्थानीय व्यक्ति यहाँ नेपालीमा लेख्नुहोस् (Local person types in Nepali here)",
                              key="local_text", placeholder="जस्तै: यो पाँच सय रुपैयाँ हो।")
    if st.button(f"Translate to {tourist_language}", type="primary", use_container_width=True):
        if local_text.strip():
            with st.spinner("Translating..."):
                result = translate(local_text, tourist_language)
            st.session_state.to_tourist = result if result else ("error", "")
        else:
            st.warning("कृपया पहिले केही लेख्नुहोस्। (Please type something first.)")

    if "to_tourist" in st.session_state:
        translation, pronunciation = st.session_state.to_tourist
        if translation == "error":
            st.error("Sorry, I couldn't reach the AI right now. Please try again in a minute.")
        else:
            st.write("**They said:**")
            show_big(translation, "", "💬")

    st.caption("Translations are made by AI and may not be perfect. "
               "For prices and important details, double-check with the person.")


# =====================================================================
# MODE 3: WHAT IS THIS? (photo recognition)
# =====================================================================
def identify_photo(image_bytes, mime_type, reply_language, visitor_question=""):
    """Ask the AI which place is in the photo. Returns a dict, or None if the AI is unavailable."""
    place_names = ", ".join(place.split(" (")[0] for place in places)

    if visitor_question.strip():
        question_part = f"""
Step 3: The visitor also asks: "{visitor_question}"
Answer this question in your explanation, using ONLY the INFORMATION below and what you can
clearly see in the photo. If the answer is not in the information, say you don't know."""
    else:
        question_part = ""

    prompt = f"""You are a tour guide for Bhaktapur, Nepal. A visitor has taken this photo.

Step 1: Decide whether the photo shows one of these places: {place_names}.
Only choose a place if you can really see features that match the INFORMATION below.
If it is not one of these places, or you are not sure, use "unknown".

Step 2: Write a short, friendly explanation for the visitor in {reply_language}:
- If you identified a place, describe what they are looking at using ONLY the INFORMATION below,
  and point out one or two things they can spot in their photo.
- If the place is "unknown", describe what you can see in general terms, clearly say it is not one
  of the places you have verified information about, and do not invent history or facts.
{question_part}

Return JSON with exactly these keys:
"place": the exact place name from the list above, or "unknown"
"confidence": "high", "medium" or "low"
"explanation": the explanation, using Markdown formatting

INFORMATION:
{knowledge}"""

    image = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)

    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=[image, prompt],
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            return json.loads(response.text)
        except Exception:
            continue  # this model is busy (or gave a bad reply), try the next one
    return None


if mode == "📸 What is this?":
    st.subheader("📸 What is this?")
    st.write("Take or upload a photo of a temple, square or statue, and I'll tell you what you're looking at.")

    reply_label = st.selectbox("Reply in", list(TOURIST_LANGUAGES.keys()), index=1, key="photo_language")
    reply_language = TOURIST_LANGUAGES[reply_label]

    upload_tab, camera_tab = st.tabs(["🖼️ Upload a photo", "📷 Take a photo"])
    with upload_tab:
        uploaded = st.file_uploader("Choose a photo", type=["jpg", "jpeg", "png", "webp"])
    with camera_tab:
        captured = st.camera_input("Point your camera at a place")

    photo = captured or uploaded

    if photo is not None:
        st.image(photo, use_container_width=True)

        photo_question = st.text_input(
            "❓ Ask something about this photo (optional)",
            placeholder="e.g. What are the statues on the stairs?  /  How old is this?",
            key="photo_question",
        )

        # A short fingerprint of the photo and question, so an old answer is never shown for a new one
        photo_id = hashlib.md5(photo.getvalue() + photo_question.encode("utf-8")).hexdigest()

        button_label = "🔍 Identify and answer" if photo_question.strip() else "🔍 Identify this place"
        if st.button(button_label, type="primary", use_container_width=True):
            with st.spinner("Looking at your photo..."):
                result = identify_photo(photo.getvalue(), photo.type or "image/jpeg",
                                        reply_language, photo_question)
            st.session_state.photo_result = result if result else {"error": True}
            st.session_state.photo_result_id = photo_id

        if st.session_state.get("photo_result_id") == photo_id:
            result = st.session_state.photo_result
            if result.get("error"):
                st.error("Sorry, I couldn't reach the AI right now. Please try again in a minute.")
            else:
                place = result.get("place", "unknown")
                confidence = result.get("confidence", "low")
                badge = {"high": "🟢 High", "medium": "🟡 Medium", "low": "🔴 Low"}.get(confidence, confidence)

                if place != "unknown":
                    st.success(f"📍 **{place}** · Confidence: {badge}")
                else:
                    st.info("🤔 This doesn't look like one of the places I have verified information about.")

                st.markdown(result.get("explanation", ""))

                if place != "unknown":
                    st.button(f"💬 Ask the guide more about {place}", use_container_width=True,
                              on_click=ask, args=(f"Tell me more about {place}.",))

    st.caption("Photo recognition is done by AI and can make mistakes, especially with unclear photos. "
               "Photos are sent to Google's Gemini AI to be analysed.")
