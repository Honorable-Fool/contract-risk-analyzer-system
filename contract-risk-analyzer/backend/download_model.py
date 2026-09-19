from transformers import AutoTokenizer, AutoModelForSequenceClassification

MODEL_NAME = "nlpaueb/legal-bert-base-uncased"
SAVE_PATH = "./models/legal-bert"

print("Downloading Legal-BERT...")
tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
model = AutoModelForSequenceClassification.from_pretrained(MODEL_NAME)

tokenizer.save_pretrained(SAVE_PATH)
model.save_pretrained(SAVE_PATH)
print("Done. Model saved to", SAVE_PATH)
