from google import genai

client = genai.Client()

print("Models available to you:")
for model in client.models.list():
    if "flash" in model.name:
        print(model.name)