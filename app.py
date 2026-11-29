import os
import streamlit as st
from google import genai
from google.genai import types

# ---------- Page setup ----------
st.set_page_config(page_title="Bhaktapur Heritage Guide", page_icon="🛕")

st.title("🛕 Bhaktapur Heritage Guide")
st.caption("Your AI tour guide for Bhaktapur's heritage sites. Ask in any language.")

# Models to try, in order. If one is busy, we try the next one.
MODELS = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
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


# ---------- Sidebar ----------
with st.sidebar:
    st.header("Places I know about")
    for place in places:
        st.write("📍 " + place)
    st.divider()
    st.write("**Try asking:**")
    st.write("- How old is Changu Narayan?")
    st.write("- I like art. Where should I go?")
    st.write("- न्यातपोल मन्दिर कसले बनाएको हो?")
    st.divider()
    st.caption("Answers come only from verified sources. "
               "Fees and timings can change, so please confirm on site.")


# ---------- Ask the AI ----------
def ask_guide(question):
    prompt = f"""You are a friendly tour guide for Bhaktapur, Nepal.
Answer the visitor's question using ONLY the information below.
If the answer is not in the information, say you don't know.
Reply in the same language the visitor uses.

INFORMATION:
{knowledge}

VISITOR'S QUESTION: {question}"""

    for model_name in MODELS:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt
            )
            return response.text
        except Exception:
            continue  # this model is busy, try the next one
    return "Sorry, I couldn't reach the AI right now. Please try again in a minute."


# ---------- Chat history ----------
# st.session_state remembers things while the page is open
if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant",
         "content": "Namaste! 🙏 I'm your Bhaktapur heritage guide. "
                    "What would you like to know?"}
    ]

# Show all previous messages
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# The chat box at the bottom of the page
question = st.chat_input("Ask about Bhaktapur's heritage...")

if question:
    # Show and save the visitor's question
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    # Get, show and save the guide's answer
    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            answer = ask_guide(question)
        st.markdown(answer)
    st.session_state.messages.append({"role": "assistant", "content": answer})