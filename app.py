import os
import pandas as pd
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

# Approximate map locations of each place (latitude, longitude)
LOCATIONS = {
    "Changu Narayan Temple": (27.7163, 85.4279),
    "Bhaktapur Durbar Square": (27.6720, 85.4281),
    "55 Window Palace": (27.6723, 85.4286),
    "Nyatapola Temple": (27.6713, 85.4294),
    "Dattatreya Square": (27.6733, 85.4352),
    "Pottery Square": (27.6703, 85.4275),
}

# Questions shown as buttons when the chat starts
SUGGESTED_QUESTIONS = [
    "How old is Changu Narayan Temple?",
    "I like art and crafts. Where should I go?",
    "I have only 3 hours. Plan my visit.",
    "न्यातपोल मन्दिर कसले बनाएको हो?",
]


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


# ---------- Sidebar ----------
with st.sidebar:
    st.header("📍 Explore a place")
    st.caption("Tap a place to learn about it")
    for place in places:
        # Use only the main name, e.g. "Pottery Square" instead of "Pottery Square (Talako / Talakwa)"
        short_name = place.split(" (")[0]
        st.button(short_name, key="place_" + short_name, use_container_width=True,
                  on_click=ask, args=(f"Tell me about {short_name}.",))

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

with st.expander("🗺️ Map of the places"):
    map_data = pd.DataFrame(
        [{"lat": lat, "lon": lon} for lat, lon in LOCATIONS.values()]
    )
    st.map(map_data, zoom=12)
    st.caption("Locations are approximate.")


# ---------- Ask the AI (with conversation memory and streaming) ----------
def build_prompt(question):
    # Include the last few messages so the guide understands follow-up questions
    history = ""
    for message in st.session_state.messages[-6:]:
        speaker = "Visitor" if message["role"] == "user" else "Guide"
        history += f"{speaker}: {message['content']}\n"

    return f"""You are a friendly tour guide for Bhaktapur, Nepal.
Answer the visitor's question using ONLY the information below.
If the answer is not in the information, say you don't know.
Reply in the same language the visitor uses.
Keep answers clear and well organised. Use short paragraphs or bullet points.

INFORMATION:
{knowledge}

CONVERSATION SO FAR:
{history}

VISITOR'S NEW QUESTION: {question}"""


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


# ---------- Show the conversation ----------
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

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
    prompt = build_prompt(question)

    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        answer = st.write_stream(stream_answer(prompt))

    st.session_state.messages.append({"role": "assistant", "content": answer})
    st.rerun()
