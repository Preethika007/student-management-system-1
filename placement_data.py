from placement_tech_data import TECH_QUESTIONS
from question_generator import generate

QUESTIONS = {}

# CS / Technical & Logical Reasoning topics first (DSA, DBMS, OS, Networks, OOP, Reasoning)
for _topic, _items in TECH_QUESTIONS.items():
    QUESTIONS.setdefault(_topic, []).extend(_items)

# Quantitative Aptitude topics (14 topics x 90 questions each)
for _topic, _items in generate().items():
    QUESTIONS.setdefault(_topic, []).extend(_items)
