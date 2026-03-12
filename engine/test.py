from google import genai

client = genai.Client(api_key="AIzaSyBGgZqZJIdszEjlfZvUmskwzXJMaJAtPmI")

resp = client.models.generate_content(
    model="gemini-3-flash-preview",
    contents="hello"
)

print(resp.text)