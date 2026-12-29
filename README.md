# 🛕 Bhaktapur Heritage Guide

An AI tour guide for the heritage sites of Bhaktapur, Nepal. Visitors can ask questions in **any language** (English, Nepali, Hindi, Chinese and more) and get friendly answers about history, legends, things to see and visitor tips.

### 🌐 [Try it live → guidetobhaktapur.streamlit.app](https://guidetobhaktapur.streamlit.app/)

![Screenshot of the Bhaktapur Heritage Guide](screenshot.png)

## The problem

Bhaktapur is home to two of the Kathmandu Valley's seven UNESCO World Heritage monument zones, Bhaktapur Durbar Square and Changu Narayan Temple, and welcomes hundreds of thousands of foreign visitors every year. Many of them can't find or afford a guide who speaks their language, and information online is scattered and often contradictory.

## What it does

- 💬 **Chat-based guide:** ask anything about Bhaktapur's heritage sites in plain language
- 🌐 **Multilingual:** replies in the same language the visitor uses
- ✅ **Grounded answers:** the AI answers **only** from a curated, sourced knowledge base, and says "I don't know" when the information isn't there, instead of making things up
- ⚖️ **Honest about uncertainty:** where sources disagree (for example, the age of Changu Narayan Temple), the guide says so
- 📸 **What is this?** Take or upload a photo and the description starts by itself. The guide points out the statues, carvings and windows it can see, says where they are in the photo, and explains what they mean, with a link to the source
- 🔍 **Seen or verified:** "What I see" is kept apart from "Verified history". For a place it doesn't know, the guide still describes the photo but gives no history
- 🗣️ **Talk to locals:** a two-way translator so tourists can talk with shopkeepers, drivers and temple caretakers. The tourist types in their language and the app shows it in large Nepali text with a pronunciation guide; the local replies in Nepali and the app translates it back
- 🧠 **Conversation memory:** understands follow-up questions like "Who built it?"
- ✍️ **Streaming answers:** replies appear word by word, like a real chat
- 👆 **One-tap exploring:** tap a place or a suggested question instead of typing
- 🗺️ **Interactive map** of all the heritage sites
- 🎨 **Heritage theme** inspired by Bhaktapur's brick temples and carved wood
- 🔁 **Model fallback:** if one AI model is busy, the app automatically tries the next one

## Places covered

- Changu Narayan Temple
- Bhaktapur Durbar Square
- Nyatapola Temple
- 55 Window Palace
- Dattatreya Square and the Peacock Window
- Pottery Square

## How it works

1. Each heritage site is stored as a text file in the `data/` folder, with its sources and a "last checked" date.
2. When a visitor asks a question, the app gives Google's Gemini model the knowledge base together with strict instructions to answer only from it.
3. In photo mode, the image goes to Gemini (multimodal AI) with the knowledge base and `data/visual_details.json`, a sourced list of architectural details. Gemini reports what it sees and which entry each detail matches. `photo_guide.py` then checks the report: a meaning is shown only if it points to a real entry that fits the place, and history only if the place was recognised with medium or high confidence.
4. Everything is shown in a web interface built with Streamlit.

## Tech stack

- **Python**
- **Streamlit** for the web interface
- **Google Gemini API** (`google-genai`) as the large language model

## Run it yourself

1. Clone this repository and open the folder.
2. Install the libraries:
   ```
   pip install -r requirements.txt
   ```
3. Get a free API key from [Google AI Studio](https://aistudio.google.com) and save it as an environment variable called `GEMINI_API_KEY`.
4. Start the app:
   ```
   python -m streamlit run app.py
   ```

## Data sources

Information was collected from the UNESCO World Heritage Centre, Wikipedia and published travel guides. Every data file lists its sources and the date it was last checked. Entry fees and opening times can change, so visitors should confirm them on site.

## Future plans

- Add more heritage sites across the Kathmandu Valley
- Add local stories collected from people living around the sites
- Smarter search (RAG) so the guide can scale to hundreds of places
- Voice input and audio answers for visitors on the move

## Author

**Parasar Neupane**, BSc IT (Artificial Intelligence & Machine Learning)
📍 Changu Narayan, Bhaktapur, Nepal
✉️ parasarneupane22@gmail.com