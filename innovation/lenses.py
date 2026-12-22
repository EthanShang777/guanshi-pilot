"""Constrained alternative drafts use unchanged Chinese source excerpts and test protocols.

No rankings or campaign amounts are repeated in prose. This path still needs a
valid selection and a separate model review. Each lens describes an experiment,
never a measured result.
"""
import re

# heading question, user problem, verification protocol
TESTS={
    '桌面金属打印': (
        '能缩短打样时间吗',
        '设计师改完图纸，希望当天就能装上新的金属零件。把机器放到工作台上，究竟省下了哪几道工序？',
        '请各家按同一份图纸做一个带螺纹的小零件，从提交文件开始计时，记录备料、成形、处理和返工，直到能拧进同一套工装。把外包加工和物流也计入对照，哪种方式最早能试装？'),
    '机械键盘': (
        '值得换掉手上的旧键盘吗',
        '每天长时间打字的人，换一把键盘究竟能省下多少纠错和调整坐姿的时间？',
        '让同一组人用新旧键盘输入同一段文字，交换顺序再试，记录误触次数和修改用时。连续使用一周后，有多少人主动换回原来的键盘？'),
    '会议记录':(
        '谁能少做一次会后整理',
        '一场讨论结束以后，负责人还得逐条确认任务、人员和期限。记录工具能帮团队省掉哪些核对工作？',
        '在参会人同意后，用同一场模拟会议测试口音、插话和临时修改的截止时间。对照人工记录逐条核验，修订到能够发给同事时，一共花了多久？'),
    '语音输入':(
        '真的比打字更快吗',
        '在安静的办公室里临时回一条消息，从准备输入到确认发送，用口述能省下多少操作？',
        '请同一组人在办公室和街边分别口述一段包含数字与人名的消息，再用键盘输入相同内容。从开始记录到改完错字，哪种方式更快？'),
    '编程助手':(
        '能省掉多少返工',
        '开发者希望更快交付一个小改动。把读代码、审查和补测试的时间都算上，助手能省下多少工作？',
        '选一组已有验收测试的维护任务，从相同的代码版本开始，对照人工处理的用时。将人工审查、失败重试和回滚计入，最终能通过测试的改动有多少？'),
    '智能戒指':(
        '能让手机留在口袋里吗',
        '通勤途中临时想记住一件事，用戴在手上的设备，能否少一次找手机、开应用和确认保存的动作？',
        '给每位试用者安排同一组随手记录任务，统计误触、补录、解锁手机校对的次数。试用期结束后，多少任务能从头到尾都在戒指上完成？')
}

CONTEXT={
    'crowd':'支持人数更多的项目，可能只是上线更早，或者设置了门槛更低的支持档位。把观察窗口对齐，再看每天增加多少支持者、多少人取消支持，才能更好地比较早期需求。能否按期交付，仍要等首批用户收到实物后验证。',
    'gh':'开源项目在短时间内新增不少星标，适合进一步查看开发者为什么关注它。要判断能否长期使用，还要把围观和实际采用分开。可以跟踪公开问题中有多少来自真实项目、反馈能否复现，以及维护者是否给出了可用的修复。',
    'ph':'新品发布日的排名能帮助我们发现获得关注的工具。愿意看一眼和愿意改变原来的工作习惯有很大距离。可以在试用结束后再回访同一批用户，看看他们是否继续使用、哪些步骤仍然依赖原有工具，以及最后由谁决定付费。',
}


def compose(pick):
    key=pick['key']
    rows=pick['facts']
    kind=rows[0]['kind']
    if key not in TESTS or kind not in CONTEXT or any(r['kind']!=kind for r in rows):
        return None
    excerpts=[]
    for r in rows:
        desc=r['description'].strip('。 ')
        name=r['name'].split(':')[0].split('/')[-1]
        if len(re.findall('[一-龥]',desc))<8 or len(name)>22:return None
        excerpts.append(f'{name} 的方案是{desc}。')
    title,lead,watch=TESTS[key]
    comparison=''.join(excerpts)+'比较这类产品，不能只看设备本身。准备工作要花多久，出了错能不能就地补救，都会影响实际用时。'
    return dict(title=key+title+'？',lead=lead,comparison=comparison,analysis=CONTEXT[kind],watch=watch)
