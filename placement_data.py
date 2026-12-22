from question_generator import generate

QUESTIONS = {}

for _topic, _items in generate().items():
    QUESTIONS.setdefault(_topic, []).extend(_items)