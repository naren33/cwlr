from __future__ import annotations

import json
import re


def create_training_sample(text: str, title: str) -> tuple[str, dict] | None:
    """
    Finds the start and end character indices for a title within a text
    and formats it for spaCy training.
    """
    start = text.find(title)
    if start == -1:
        # If the exact string isn't found, it might be due to whitespace differences.
        # Try a regex approach that's more flexible with whitespace.
        title_pattern = r"\s*".join(re.escape(word) for word in title.split())
        match = re.search(title_pattern, text)
        if not match:
            print(f"Warning: Could not find title '{title}' in text '{text}'")
            return None
        start = match.start()
        end = match.end()
    else:
        end = start + len(title)

    return (text, {"entities": [(start, end, "JOB_TITLE")]})


# --- Step 1: Define your raw data and the titles you want to label ---
# In a real project, you would gather 100s of resume texts.
RAW_SAMPLES = [
    {
        "text": "Narendra Test\nSenior QA Automation Engineer\n6+ years experience in Qualcomm",
        "title": "Senior QA Automation Engineer",
    },
    {
        "text": "John Doe | Software Developer | New York, NY",
        "title": "Software Developer",
    },
    {
        "text": "Jane Smith, PMP\nProject Manager with a background in agile methodologies.",
        "title": "Project Manager",
    },
    {
        "text": "Summary: A highly skilled Data Scientist with expertise in Python and ML.",
        "title": "Data Scientist",
    },
    {
        "text": "Current Role: Lead DevOps Engineer at TechCorp",
        "title": "Lead DevOps Engineer",
    },
    {
        "text": "Embedded Systems Engineer\nSpecializing in C++ and RTOS for IoT devices.",
        "title": "Embedded Systems Engineer",
    },
    {
        "text": "Contact: jane.d@email.com | (555) 123-4567 | San Francisco\n\nPROFESSIONAL EXPERIENCE\n\nXYZ Corp.\nStaff Site Reliability Engineer\nJan 2020 - Present",
        "title": "Staff Site Reliability Engineer",
    },
]


def main():
    """
    Main function to generate and save the training data.
    """
    print("Creating NER training data...")
    TRAIN_DATA = []
    for sample in RAW_SAMPLES:
        training_sample = create_training_sample(sample["text"], sample["title"])
        if training_sample:
            TRAIN_DATA.append(training_sample)

    # --- Step 2: Save the data to a file ---
    # Saving as a JSONL (JSON Lines) file is a common practice.
    output_path = "ner_job_title_train_data.jsonl"
    with open(output_path, "w", encoding="utf-8") as f:
        for item in TRAIN_DATA:
            f.write(json.dumps(item) + "\n")

    print(f"Successfully created {len(TRAIN_DATA)} training samples.")
    print(f"Training data saved to: {output_path}")


if __name__ == "__main__":
    main()