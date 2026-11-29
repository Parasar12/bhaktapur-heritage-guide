import os
from google import genai
from google.genai import types

# 1. Read ALL the files in the data folder
knowledge = ""
for filename in os.listdir("data"):
    if filename.endswith(".txt"):
        with open("data/" + filename, encoding="utf-8") as f:
            knowledge += f.read() + "\n\n"

# 2. Connect to Gemini (it finds your saved key automatically)
# Give up on a model if it doesn't answer within 30 seconds
client = genai.Client(http_options=types.HttpOptions(timeout=30000))

# Models to try, in order. If one is busy, we try the next one.
MODELS = [
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
]

print("Namaste! I am your Bhaktapur Heritage Guide.")
print("Ask me anything. Type 'bye' to stop.")

# 3. Keep answering questions until the visitor types 'bye'
while True:
    question = input("\nYou: ")

    if question.lower() == "bye":
        print("Guide: Dhanyabad! Enjoy your visit to Bhaktapur.")
        break

    prompt = f"""You are a friendly tour guide for Bhaktapur, Nepal.
Answer the visitor's question using ONLY the information below.
If the answer is not in the information, say you don't know.
Reply in the same language the visitor uses.

INFORMATION:
{knowledge}

VISITOR'S QUESTION: {question}"""

    # Try each model in the list until one works
    for model_name in MODELS:
        print(f"(Asking {model_name}...)")
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt
            )
            print("Guide:", response.text)
            break  # it worked, so stop trying other models
        except Exception as error:
            print(f"(Model {model_name} is not available right now, trying the next one...)")
    else:
        print("Guide: Sorry, I couldn't reach the AI right now. Please try again later.")