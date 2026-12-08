"""Existing v1 generation/review prompt; preserve text and newline delimiters."""
import json

def build_prompt(context, manual, review=False):
    scenario = context["scenario"]
    instruction = ('审查以下手工用例，指出有证据的问题、缺失及不确定性，不要声称已执行。用中文文本回答。' if review else
                   '返回JSON数组，每项含title,precondition,steps,expected,risk字符串。risk从给定风险选取，给出具体输入及可验证断言，不要声称已执行。只输出JSON。')
    # Do not send seed sample answers to the model.
    prompt = instruction+'\n需求：'+scenario['requirement']+'\n风险：'+json.dumps(scenario['risks'],ensure_ascii=False)+'\n手工用例：'+json.dumps(manual,ensure_ascii=False)
    prompt += '\n关联条款：'+json.dumps(context['clauses'],ensure_ascii=False)+'\n关联知识：'+json.dumps(context['knowledge'],ensure_ascii=False)
    return prompt
