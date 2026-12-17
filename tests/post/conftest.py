from convlathe.model.document import Job, ProjectTool, Operation
from convlathe.plan.moves import Move, MoveKind as K, Purpose as P, OpResult, Plan
from convlathe.profiles import INDUSTRY_ZX
from convlathe.post.linuxcnc import post
from convlathe.units import Units
def demo(units=Units.INCH):
    job = Job(name="Demo", units=units, tools=[ProjectTool("t1",1,"turn_od",nose_radius=0.4,insert="CNMG", description="CNMG 432")],
              operations=[Operation("rough","rough_turn","Rough OD",tool_id="t1"), Operation("fin","finish","Finish OD",tool_id="t1")])
    mv=[Move(K.EVENT, purpose=P.TOOL_CHANGE, event={"type":"tool_change","tool":1}, op_id="rough"),
        Move(K.RAPID,(2,16.4),P.APPROACH,op_id="rough"),
        Move(K.FEED,(-19.6,16.4),P.CUT,feed=0.2,op_id="rough",pass_id=1),
        Move(K.RAPID,(-19.6,17.4),P.EXIT,op_id="rough"),
        Move(K.RAPID,(2,17.4),P.LINK,op_id="rough"),
        Move(K.RAPID,(3,15.4),P.APPROACH,op_id="fin",comp="computer"),
        Move(K.FEED,(1,15.4),P.ENTRY,feed=0.1,op_id="fin",comp="control"),
        Move(K.FEED,(-19.6,15.4),P.CUT,feed=0.1,op_id="fin",comp="control",pass_id=1),
        Move(K.FEED,(-19.6,20),P.CUT,feed=0.1,op_id="fin",comp="control",pass_id=1),
        Move(K.ARC_CCW,(-20,20.4),P.CUT,feed=0.1,center=(-20,20),op_id="fin",comp="control",pass_id=1),
        Move(K.FEED,(-30,20.4),P.CUT,feed=0.1,op_id="fin",comp="control",pass_id=1),
        Move(K.RAPID,(-30,22),P.EXIT,op_id="fin",comp="computer"),
        Move(K.RAPID,(50,50),P.PARK,op_id=None),
    ]
    for i,m in enumerate(mv): m.move_id=f"{m.op_id or 'job'}:{i}"
    plan=Plan(3,mv,[OpResult("rough",tool_number=1,spindle={"rpm":800}),OpResult("fin",tool_number=1,spindle={"rpm":1200})])
    return plan, job


import pytest


@pytest.fixture
def demo_job():
    return demo
