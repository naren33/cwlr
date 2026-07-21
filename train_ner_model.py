from __future__ import annotations

import json
import random
from pathlib import Path

import spacy
from spacy.tokens import DocBin
from spacy.training.example import Example


def load_training_data(file_path: str | Path) -> list[tuple]:
    """Loads training data from a JSONL file."""
    data = []
    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            try:
                data.append(json.loads(line))
            except json.JSONDecodeError:
                print(f"Warning: Skipping malformed line: {line.strip()}")
    return data


def main(
    model: str | None = None,
    output_dir: str | Path = "../ner_job_title_model",
    n_iter: int = 30,
    train_data_path: str | Path = "ner_job_title_train_data.jsonl",
):
    """Load the data, set up the pipeline, and train the NER model."""
    output_dir = Path(output_dir)
    train_data_path = Path(train_data_path)

    if not train_data_path.exists():
        raise FileNotFoundError(
            f"Training data not found at {train_data_path}. "
            "Please run create_ner_training_data.py first."
        )

    TRAIN_DATA = load_training_data(train_data_path)

    # Create a blank English model or load a pre-existing one
    if model is not None:
        nlp = spacy.load(model)
        print(f"Loaded model '{model}'")
    else:
        nlp = spacy.blank("en")
        print("Created blank 'en' model")

    # Create a new NER pipe and add it to the pipeline
    if "ner" not in nlp.pipe_names:
        ner = nlp.add_pipe("ner", last=True)
    else:
        ner = nlp.get_pipe("ner")

    # Add the "JOB_TITLE" label to the NER pipe
    ner.add_label("JOB_TITLE")

    # Get names of other pipes to disable them during training
    pipe_exceptions = ["ner", "trf_wordpiecer", "trf_tok2vec"]
    other_pipes = [pipe for pipe in nlp.pipe_names if pipe not in pipe_exceptions]

    with nlp.disable_pipes(*other_pipes):  # only train NER
        optimizer = nlp.begin_training()
        print("Training the model...")
        print(f"{'#':^5} | {'LOSS':^10} | {'PRECISION':^10} | {'RECALL':^10} | {'F-SCORE':^10}")
        
        for itn in range(n_iter):
            random.shuffle(TRAIN_DATA)
            losses = {}
            for text, annotations in TRAIN_DATA:
                doc = nlp.make_doc(text)
                example = Example.from_dict(doc, annotations)
                nlp.update([example], drop=0.5, sgd=optimizer, losses=losses)
            
            if itn % 5 == 0:
                print(f"{itn:^5} | {losses.get('ner', 0.0):<10.2f} | {'...':^10} | {'...':^10} | {'...':^10}")

    # Save the trained model to the output directory
    if not output_dir.exists():
        output_dir.mkdir(parents=True)
    nlp.to_disk(output_dir)
    print(f"Saved model to {output_dir}")

    # Test the trained model
    print("\nTesting the trained model:")
    doc = nlp("Narendra Test, Senior QA Automation Engineer, based in Hyderabad.")
    for ent in doc.ents:
        print(f"  - Found entity: '{ent.text}', Label: {ent.label_}")


if __name__ == "__main__":
    main()