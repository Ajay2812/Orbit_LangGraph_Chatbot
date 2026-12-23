"""A bounded arithmetic parser: no eval, imports, attributes or arbitrary calls."""
import ast
import math
import operator

OPS = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul,
       ast.Div:operator.truediv, ast.FloorDiv:operator.floordiv, ast.Mod:operator.mod,
       ast.Pow:operator.pow}
FUNCS = {"sqrt":math.sqrt, "log":math.log, "sin":math.sin, "cos":math.cos,
         "tan":math.tan, "abs":abs, "round":round}

def calculate(expression: str):
    if len(expression) > 200:
        raise ValueError("Expression too long")
    tree = ast.parse(expression, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 80:
        raise ValueError("Expression too complex")

    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int,float):
            value = node.value
        elif isinstance(node, ast.Name) and node.id in {"pi","e"}:
            value = {"pi":math.pi,"e":math.e}[node.id]
        elif isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd,ast.USub):
            value = visit(node.operand)
            if isinstance(node.op, ast.USub): value = -value
        elif isinstance(node,ast.BinOp) and type(node.op) in OPS:
            a,b = visit(node.left),visit(node.right)
            if isinstance(node.op,ast.Pow) and abs(b)>100:
                raise ValueError("Exponent too large")
            value = OPS[type(node.op)](a,b)
        elif isinstance(node, ast.Call) and isinstance(node.func,ast.Name) and node.func.id in FUNCS and not node.keywords and len(node.args)==1:
            value = FUNCS[node.func.id](visit(node.args[0]))
        else:
            raise ValueError("Unsupported arithmetic expression")
        if type(value) not in (int,float) or abs(value)>1e100 or not math.isfinite(value):
            raise ValueError("Result outside supported range")
        return value
    return visit(tree.body)
