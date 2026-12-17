"""Optional examples for a new, empty local judge."""
from app.core.database import SessionLocal
from app.models import Problem, TestCase, Topic


def seed():
    with SessionLocal() as db:
        if db.query(Problem).first():
            return
        examples = [
            ("Pair sum", "EASY", "Arithmetic", "Return the sum of two integers. Each integer is supplied on a separate line.", "pairSum", [("a","integer"),("b","integer")],
             [("3\n4","7"),("-2\n5","3"),("0\n0","0"),("-10\n-7","-17")]),
            ("Largest rise", "MEDIUM", "Arrays", "Given an array of daily prices, find the largest increase from an earlier day to a later day. Return zero if the price never rises.", "largestRise",[("prices","list<integer>")],
             [("[7,1,5,3,6,4]","5"),("[5,4,3]","0"),("[1]","0"),("[2,9,1,4]","7")]),
            ("Count the vowels", "EASY", "Strings", "Count the vowels in a lowercase English word. Vowels are a, e, i, o and u.", "vowelCount",[("word","string")],
             [("hello","2"),("sky","0"),("aeiou","5"),("apple","2")])
        ]
        for title, difficulty, topic, description, name, params, cases in examples:
            db.add(Problem(title=title, description=description, difficulty=difficulty, time_limit=5,
                topics=[Topic(name=topic)],
                signature_schema={"function_name":name, "parameters":[{"name":n, "type":t} for n,t in params], "return_type":"integer"},
                test_cases=[TestCase(input_data=data, expected_output=expected, is_hidden=i>=2)
                            for i,(data,expected) in enumerate(cases)]))
        db.commit()
