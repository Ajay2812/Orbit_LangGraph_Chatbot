import math
import unittest
from calculator import calculate
from embeddings import hash_vectors
from rag import split_text

class CoreTests(unittest.TestCase):
    def test_arithmetic(self):
        self.assertEqual(calculate("(18/100)*45000"),8100)
        self.assertEqual(calculate("sqrt(144)+2**3"),20)

    def test_rejects_unsafe(self):
        for expression in ["__import__('os')","(1).__class__","2**10000","1/0","[1,2]"]:
            with self.assertRaises((ValueError,ArithmeticError,SyntaxError,TypeError)):
                calculate(expression)

    def test_embeddings(self):
        a,b,c=hash_vectors(["machine learning models","machine learning models","geography rivers"])
        self.assertEqual(a,b)
        self.assertNotEqual(a,c)
        self.assertEqual(len(a),1024)
        self.assertAlmostEqual(math.sqrt(sum(x*x for x in a)),1)

    def test_chunks(self):
        text="a"*2500
        chunks=split_text(text)
        self.assertEqual([len(x) for x in chunks],[1000,1000,800])
        self.assertEqual(split_text("   "),[])

if __name__=="__main__": unittest.main()
