from .pipeline import resume_analyze


def analyze(rows, parameter):
    """一次完整的工况提取 + 整组留验盲验（无断点的纯函数入口）。"""
    result, _checkpoint = resume_analyze(rows, parameter)
    return result
