import numpy as np
from datasets import load_dataset

from baseline_ledgar import load_mapping, map_labels

category_map, categories = load_mapping()
label_to_id = {name: i for i, name in enumerate(categories)}
risk_ids = [i for i, name in enumerate(categories) if name != "NO_RISK"]
assert len(categories) == 6 and len(risk_ids) == 5

dataset = load_dataset("coastalcph/lex_glue", "ledgar")
label_names = dataset["train"].features["label"].names
y = np.asarray(
    map_labels(dataset["test"], label_names, category_map, label_to_id),
    dtype=int,
)
bert = np.load("models/bert_test_predictions.npy")
svm = np.load("models/baseline_test_predictions.npy")

assert y.shape == bert.shape == svm.shape == (10_000,)
assert round(np.mean(bert == y), 4) == 0.9746, "Unexpected Legal-BERT predictions"
assert round(np.mean(svm == y), 4) == 0.9704, "Unexpected SVM predictions"

n_classes = len(categories)
support = np.bincount(y, minlength=n_classes)


def risk_weighted_f1(pred):
    predicted = np.bincount(pred, minlength=n_classes)
    correct = np.bincount(y[pred == y], minlength=n_classes)
    f1 = 2 * correct[risk_ids] / (support[risk_ids] + predicted[risk_ids])
    return np.average(f1, weights=support[risk_ids])


bert_f1 = risk_weighted_f1(bert)
svm_f1 = risk_weighted_f1(svm)
observed = bert_f1 - svm_f1

rng = np.random.default_rng(42)
trials = 10_000
at_least_as_large = 0
for _ in range(trials):
    swap = rng.random(len(y)) < 0.5
    permuted_bert = np.where(swap, svm, bert)
    permuted_svm = np.where(swap, bert, svm)
    difference = risk_weighted_f1(permuted_bert) - risk_weighted_f1(permuted_svm)
    at_least_as_large += difference >= observed - 1e-12

p = (at_least_as_large + 1) / (trials + 1)
print(f"Legal-BERT five-risk weighted F1: {bert_f1:.6f}")
print(f"SVM five-risk weighted F1:        {svm_f1:.6f}")
print(f"Difference (Legal-BERT − SVM):    {observed:+.6f}")
print(f"Paired permutation p (one-sided): {p:.6f}")