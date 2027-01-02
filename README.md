# 🛕 Guide (मार्गदर्शक)

An AI guide to Nepal's heritage, starting with the sites of Bhaktapur. Visitors can ask questions in **any language** (English, Nepali, Hindi, Chinese and more) and get friendly answers about history, legends, things to see and visitor tips.

### 🌐 [Try it live → guidetobhaktapur.streamlit.app](https://guidetobhaktapur.streamlit.app/)

![Screenshot of the first page](screenshot.png)

## The problem

Bhaktapur is home to two of the Kathmandu Valley's seven UNESCO World Heritage monument zones, Bhaktapur Durbar Square and Changu Narayan Temple, and welcomes hundreds of thousands of foreign visitors every year. Many of them can't find or afford a guide who speaks their language, and information online is scattered and often contradictory.

## What it does

- 💬 **Chat-based guide:** ask anything about Bhaktapur's heritage sites in plain language
- 🌐 **Your language first:** the app opens with a choice of language, and the whole app follows it: buttons, places, questions and answers. 15 languages are fully translated. For 53 more, the buttons stay in English and the AI answers in the visitor's language
- ✅ **Grounded answers:** the AI answers **only** from a curated, sourced knowledge base, and says "I don't know" when the information isn't there, instead of making things up
- ⚖️ **Honest about uncertainty:** where sources disagree (for example, the age of Changu Narayan Temple), the guide says so
- 📸 **What is this?** Take or upload a photo and the description starts by itself. The guide points out the statues, carvings and windows it can see, says where they are in the photo, and explains what they mean, with a link to the source
- 🔍 **Seen or verified:** "What I see" is kept apart from "Verified history". For a place it doesn't know, the guide still describes the photo but gives no history
- 🗣️ **Talk to locals:** a two-way translator so tourists can talk with shopkeepers, drivers and temple caretakers. The tourist types in their language and the app shows it in large Nepali text with a pronunciation guide; the local replies in Nepali and the app translates it back
- 🔎 **Smart search (RAG):** finds the few passages that matter for each question, answers only from them, and shows the sources and the passages it used
- 🧠 **Conversation memory:** understands follow-up questions like "Who built it?"
- ✍️ **Streaming answers:** replies appear word by word, like a real chat
- 👆 **One-tap exploring:** tap a place or a photo instead of typing
- 🗺️ **Places page:** every place by area, with a map and a one-line description. Tap a place to ask the guide about it
- 🎨 **Made for phones**, with one search box on the first page. Change the look in `style.css` and `.streamlit/config.toml`, and the name in `SITE_NAME` at the top of `app.py`
- 🔁 **Model fallback:** if one AI model is busy, the app automatically tries the next one

## Places covered

32 places across Bhaktapur District, grouped by area on the Places page:

- **Durbar Square and Taumadhi:** 55 Window Palace, Bhairavnath Temple, Bhaktapur Durbar Square, National Art Museum, Nyatapola Temple, Tadhunchen Bahal, Til Madhav Narayan Temple, Vatsala Durga Temple
- **Dattatreya and the east:** Bhimsen Temple, Brass and Bronze Museum, Dattatreya Square, Nava Durga Temple and the Navadurga Dance, Wakupati Narayan Temple, Woodcarving Museum
- **Squares, ponds and river:** Hanuman Ghat, Khalna Tole, Pottery Square, Siddha Pokhari
- **Madhyapur Thimi:** Madhyapur Thimi and Balkumari Temple, Mahalaxmi Temple of Bode, Nil Barahi Temple, Siddhi Ganesh Temple
- **Changunarayan and Nagarkot:** Changu Museum, Changu Narayan Temple, Living Traditions Museum, Nagarkot
- **Suryabinayak and the south:** Anantalingeshwor Mahadev Temple, Ashapuri Mahadev Temple, Doleshwor Mahadev Temple, Kailashnath Mahadev Statue, Ranikot, Suryavinayak Temple

To add a place, add one text file to `data/` and run `python build_index.py`. The top lines give its name, area and map position (see `places.py`), and the Places page, map and AI guide pick it up.

## Languages

The words of the app are in `translations/`, one file per language. To correct a translation, edit the text on the right-hand side in that file. To add a language, copy a file, translate it and add a line to `APP_LANGUAGES` in `languages.py`. A new place shows in English until its name and description are added under `places` in each file, and the tests list what is missing.

The translations were written by AI and have not been checked by native speakers yet.

## How it works

1. Each heritage site is stored as a text file in the `data/` folder, with its sources and a "last checked" date.
2. When a visitor asks a question, the app gives Google's Gemini model the knowledge base together with strict instructions to answer only from it.
3. In photo mode, the image goes to Gemini (multimodal AI) with the knowledge base and `data/visual_details.json`, a sourced list of architectural details. Gemini reports what it sees and which entry each detail matches. `photo_guide.py` then checks the report: a meaning is shown only if it points to a real entry that fits the place, and history only if the place was recognised with medium or high confidence.
4. Everything is shown in a web interface built with Streamlit.

## Smart search (RAG)

Once the search index is built, step 2 above changes: the app first **finds** the 8 best passages, by meaning and by words, and gives Gemini only those plus a one-line list of all the places. Answers cite their passages, and "How I found this" under each answer shows what the search picked. If the index is missing or out of date, or the search can't be reached, the app sends the whole knowledge base as before.

Build the index once, and again after any change in `data/`, then commit `index/embeddings.npz`:

```
python build_index.py
```

Test it with the 69 questions in `evaluation/questions.json`:

```
python evaluate.py search
python evaluate.py answers
```

[docs/rag.md](docs/rag.md) explains how each part works and why it was built this way.

## Tech stack

- **Python**
- **Streamlit** for the web interface
- **Google Gemini API** (`google-genai`) as the large language model, and for the embeddings behind the search
- **NumPy** to compare the embeddings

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

## Photos

The photos in `static/photos/` come from Wikimedia Commons, cropped and resized. Each one belongs to its photographer and keeps its own Creative Commons licence, listed in `static/photos/credits.json` and shown in the app. To use your own photo for a place, save it as `static/photos/<name of its file in data>.jpg` and add its entry to `credits.json`.

## Future plans

- Add heritage sites from the rest of the Kathmandu Valley
- Add local stories collected from people living around the sites
- Voice input and audio answers for visitors on the move

## Author

**Parasar Neupane**, BSc IT (Artificial Intelligence & Machine Learning)
📍 Changu Narayan, Bhaktapur, Nepal
✉️ parasarneupane22@gmail.com
