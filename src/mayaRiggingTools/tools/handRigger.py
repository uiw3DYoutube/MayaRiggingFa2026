import importlib
import mayaRiggingTools.core.mayaUtilities
importlib.reload(mayaRiggingTools.core.mayaUtilities)

from mayaRiggingTools.core.mayaWidget import QMayaWidget
from mayaRiggingTools.core.mayaUtilities import (CreateFKCircleControllerWithDrivenGrpForJnt,
                                                CreatePlus,
                                                GetChildJnts,
                                                GetPosAsMVec,
                                                SetPosToMVec,
                                                LockAndHideTransforms
                                                )
from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox,
                               QDoubleSpinBox, QComboBox, QCheckBox)
from PySide6.QtGui import QRegularExpressionValidator

import maya.cmds as mc
from maya.OpenMaya import MVector


class HandRiggerException(Exception):
    pass


# finger types, in the order they sit on the hand (thumb side to pinky side).
# a finger's type is found by looking for one of the keywords in its root joint name.
FINGER_TYPES = [
    ("thumb",  ["thumb"]),
    ("index",  ["index", "point"]),
    ("middle", ["middle", "mid"]),
    ("ring",   ["ring"]),
    ("pinky",  ["pinky", "pinkie", "little"]),
]
OTHER_FINGER = "other" # used when a finger name doesn't match any keyword

# global attributes go from -10 to 10, 10 means the joints rotate 90 degrees
DEGREES_PER_UNIT = 9.0

# predefined poses, values are in the same -10 to 10 units as the global attributes.
# "bend": how much each finger type bends.
# "spread": how much each finger type turns sideways, negative is toward the thumb side, positive is toward the pinky side.
POSES = {
    "fist":     {"bend": {"thumb": 6, "index": 10, "middle": 10, "ring": 10, "pinky": 10, OTHER_FINGER: 10}, "spread": {}},
    "victory":  {"bend": {"thumb": 6, "index": 0,  "middle": 0,  "ring": 10, "pinky": 10, OTHER_FINGER: 0},  "spread": {"index": -2, "middle": 2}},
    "point":    {"bend": {"thumb": 6, "index": 0,  "middle": 10, "ring": 10, "pinky": 10, OTHER_FINGER: 10}, "spread": {}},
    "rock":     {"bend": {"thumb": 6, "index": 0,  "middle": 10, "ring": 10, "pinky": 0,  OTHER_FINGER: 0},  "spread": {"index": -2, "pinky": 2}},
    "thumbsUp": {"bend": {"thumb": 0, "index": 10, "middle": 10, "ring": 10, "pinky": 10, OTHER_FINGER: 10}, "spread": {}},
}


class Finger:
    def __init__(self, jnts):
        self.jnts = jnts # from the root (knuckle) to the tip
        self.fingerType = Finger.FindFingerType(jnts[0])
        self.spreadFactor = 0.0 # -1 to 1, filled in by the rigger based on where the finger sits on the hand
        self.spreadSign = 0.0 # 1 or -1, the rotation sign that turns the finger toward the pinky side, 0 means no spread

    @staticmethod
    def FindFingerType(jntName):
        lowerName = jntName.lower()
        for fingerType, keywords in FINGER_TYPES:
            for keyword in keywords:
                if keyword in lowerName:
                    return fingerType
        return OTHER_FINGER

    def GetBendAttrName(self):
        return f"{self.jnts[0]}_bend"


class HandRigger:
    def __init__(self):
        self.nameBase = None
        self.wristJnt = None
        self.controllerSize = 2
        self.bendAxis = "z"
        self.spreadAxis = "y"
        self.invertBend = False

    def CollectSelectionAsWrist(self):
        selection = mc.ls(sl=True)
        if not selection or len(selection) != 1:
            raise HandRiggerException(f"{selection} is the wrong selection, please select only the wrist joint")

        if mc.objectType(selection[0]) != "joint":
            raise HandRiggerException(f"{selection[0]} is not a joint, please select the wrist joint")

        if not GetChildJnts(selection[0]):
            raise HandRiggerException(f"{selection[0]} has no child joints, please select the wrist joint")

        self.wristJnt = selection[0]

    def CollectFingers(self):
        fingers = []
        for fingerRoot in GetChildJnts(self.wristJnt):
            jnts = [fingerRoot]
            children = GetChildJnts(fingerRoot)
            while children:
                if len(children) > 1:
                    raise HandRiggerException(f"{jnts[-1]} has more than one child joint {children}, each finger should be a single joint chain")
                jnts.append(children[0])
                children = GetChildJnts(children[0])

            if len(jnts) < 2:
                print(f"skipping {fingerRoot}, it has no child joints so it can not be a finger")
                continue

            fingers.append(Finger(jnts))

        if not fingers:
            raise HandRiggerException(f"no fingers found under {self.wristJnt}")

        self.AssignSpreadFactors(fingers)
        return fingers

    def AssignSpreadFactors(self, fingers):
        # the thumb is not spread, the rest are spread outward from the center of the hand.
        # the fingers are ordered by type (index > pinky), unrecognized fingers keep their order after them.
        typeOrder = [fingerType for fingerType, _ in FINGER_TYPES] + [OTHER_FINGER]
        spreadFingers = [finger for finger in fingers if finger.fingerType != "thumb"]
        spreadFingers.sort(key=lambda finger: typeOrder.index(finger.fingerType)) # sort is stable, keeps child order for ties

        if len(spreadFingers) < 2:
            return

        # the direction across the hand, from the first finger (index side) to the last finger (pinky side)
        pinkySideDir = GetPosAsMVec(spreadFingers[-1].jnts[0]) - GetPosAsMVec(spreadFingers[0].jnts[0])

        center = (len(spreadFingers) - 1) / 2.0
        for i, finger in enumerate(spreadFingers):
            finger.spreadFactor = (i - center) / center # -1 for the first finger, 1 for the last
            finger.spreadSign = self.GetSpreadSign(finger, pinkySideDir)

    def GetSpreadSign(self, finger, pinkySideDir):
        # a positive rotation around the spread axis moves the finger along (spreadAxis x fingerDir).
        # if that points toward the pinky side the sign is 1, otherwise -1.
        # this works no matter how the joints are oriented or mirrored (left or right hand).
        worldMatrix = mc.xform(finger.jnts[0], q=True, m=True, ws=True)
        axisStart = {"x": 0, "y": 4, "z": 8}[self.spreadAxis]
        spreadAxisWorld = MVector(*worldMatrix[axisStart:axisStart + 3])
        fingerDir = GetPosAsMVec(finger.jnts[1]) - GetPosAsMVec(finger.jnts[0])

        movingDir = spreadAxisWorld ^ fingerDir # ^ is the cross product for MVector
        return 1.0 if movingDir * pinkySideDir >= 0 else -1.0 # * is the dot product for MVector

    def RigHand(self):
        if not self.wristJnt:
            raise HandRiggerException("no wrist joint collected, please select the wrist joint and press <<<")

        if not self.nameBase:
            raise HandRiggerException("please give the rig a name base")

        fingers = self.CollectFingers()

        # everything sits under a group that follows the wrist
        handRigGrp = f"{self.nameBase}_hand_rig_grp"
        mc.group(em=True, n=handRigGrp)
        mc.matchTransform(handRigGrp, self.wristJnt)
        mc.parentConstraint(self.wristJnt, handRigGrp, mo=True)

        handCtrl, handCtrlGrp = self.CreateHandCtrl(fingers)
        mc.parent(handCtrlGrp, handRigGrp)

        bendSign = -1.0 if self.invertBend else 1.0
        for finger in fingers:
            prevCtrl = None
            # the tip joint does not get a controller, rotating it would not change anything
            for i, jnt in enumerate(finger.jnts[:-1]):
                ctrl, drivenGrp, ctrlGrp = CreateFKCircleControllerWithDrivenGrpForJnt(jnt, self.controllerSize)
                mc.parent(ctrlGrp, prevCtrl if prevCtrl else handRigGrp)
                prevCtrl = ctrl

                mc.expression(s=self.GetBendExpression(handCtrl, finger, drivenGrp, bendSign), n=f"{drivenGrp}_bend_exp")

                # only the knuckle spreads
                if i == 0 and finger.spreadSign != 0:
                    mc.expression(s=self.GetSpreadExpression(handCtrl, finger, drivenGrp), n=f"{drivenGrp}_spread_exp")

        mc.select(handCtrl)

    def CreateHandCtrl(self, fingers):
        handCtrl = CreatePlus(f"ac_{self.nameBase}_hand", self.controllerSize * 0.3)
        handCtrlGrp = f"{handCtrl}_grp"
        mc.group(handCtrl, n=handCtrlGrp)
        SetPosToMVec(handCtrlGrp, GetPosAsMVec(self.wristJnt) + MVector(0, self.controllerSize * 4, 0))
        LockAndHideTransforms(handCtrl)

        for finger in fingers:
            mc.addAttr(handCtrl, ln=finger.GetBendAttrName(), k=True, min=-10, max=10, at="double")

        mc.addAttr(handCtrl, ln="curl", k=True, min=-10, max=10, at="double")
        mc.addAttr(handCtrl, ln="spread", k=True, min=-10, max=10, at="double")

        for poseName in POSES:
            mc.addAttr(handCtrl, ln=poseName, k=True, min=0, max=1, at="double")

        return handCtrl, handCtrlGrp

    def GetBendExpression(self, handCtrl, finger, drivenGrp, bendSign):
        terms = [f"{handCtrl}.{finger.GetBendAttrName()}", f"{handCtrl}.curl"]
        for poseName, pose in POSES.items():
            poseBend = pose["bend"].get(finger.fingerType, 0)
            if poseBend != 0:
                terms.append(f"{handCtrl}.{poseName} * {poseBend}")

        return f"{drivenGrp}.r{self.bendAxis} = {bendSign * DEGREES_PER_UNIT} * ({' + '.join(terms)});"

    def GetSpreadExpression(self, handCtrl, finger, drivenGrp):
        # everything inside the brackets is "toward the pinky side" units, spreadSign turns it into the right rotation direction.
        # the global spread fans the fingers out from the center: the index side goes toward the thumb, the pinky side goes the other way.
        terms = [f"{finger.spreadFactor:.4f} * {handCtrl}.spread"]
        for poseName, pose in POSES.items():
            poseSpread = pose["spread"].get(finger.fingerType, 0)
            if poseSpread != 0:
                terms.append(f"{handCtrl}.{poseName} * {poseSpread}")

        return f"{drivenGrp}.r{self.spreadAxis} = {finger.spreadSign * DEGREES_PER_UNIT} * ({' + '.join(terms)});"


class HandRiggerWidget(QMayaWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Hand Rigger")

        self.rigger = HandRigger()

        masterLayout = QVBoxLayout()
        self.setLayout(masterLayout)

        masterLayout.addWidget(QLabel("Please Select the wrist joint:"))

        wristLayout = QHBoxLayout()
        masterLayout.addLayout(wristLayout)
        wristLayout.addWidget(QLabel("Wrist:"))
        self.wristLineEdit = QLineEdit()
        self.wristLineEdit.setReadOnly(True)
        wristLayout.addWidget(self.wristLineEdit)
        collectWristBtn = QPushButton("<<<")
        collectWristBtn.clicked.connect(self.CollectWristBtnClicked)
        wristLayout.addWidget(collectWristBtn)

        nameBaseLayout = QHBoxLayout()
        masterLayout.addLayout(nameBaseLayout)
        nameBaseLayout.addWidget(QLabel("name base:"))
        self.nameBaseLineEdit = QLineEdit()
        self.nameBaseLineEdit.setValidator(QRegularExpressionValidator("[a-zA-Z_]+[0-9]*"))
        nameBaseLayout.addWidget(self.nameBaseLineEdit)

        ctrlSizeLayout = QHBoxLayout()
        masterLayout.addLayout(ctrlSizeLayout)
        ctrlSizeLayout.addWidget(QLabel("controller size:"))
        self.ctrlSizeSpinBox = QDoubleSpinBox()
        self.ctrlSizeSpinBox.setRange(0.1, 1000)
        self.ctrlSizeSpinBox.setValue(self.rigger.controllerSize)
        self.ctrlSizeSpinBox.valueChanged.connect(self.CtrlSizeValueChanged)
        ctrlSizeLayout.addWidget(self.ctrlSizeSpinBox)

        # which local axis of the finger joints bends and spreads them depends on how the joints were oriented
        axisLayout = QHBoxLayout()
        masterLayout.addLayout(axisLayout)
        axisLayout.addWidget(QLabel("bend axis:"))
        self.bendAxisComboBox = QComboBox()
        self.bendAxisComboBox.addItems(["x", "y", "z"])
        self.bendAxisComboBox.setCurrentText(self.rigger.bendAxis)
        self.bendAxisComboBox.currentTextChanged.connect(self.BendAxisChanged)
        axisLayout.addWidget(self.bendAxisComboBox)

        axisLayout.addWidget(QLabel("spread axis:"))
        self.spreadAxisComboBox = QComboBox()
        self.spreadAxisComboBox.addItems(["x", "y", "z"])
        self.spreadAxisComboBox.setCurrentText(self.rigger.spreadAxis)
        self.spreadAxisComboBox.currentTextChanged.connect(self.SpreadAxisChanged)
        axisLayout.addWidget(self.spreadAxisComboBox)

        self.invertBendCheckBox = QCheckBox("invert bend")
        self.invertBendCheckBox.toggled.connect(self.InvertBendToggled)
        axisLayout.addWidget(self.invertBendCheckBox)

        rigBtn = QPushButton("Rig Hand")
        rigBtn.clicked.connect(self.RigBtnClicked)
        masterLayout.addWidget(rigBtn)

    def CollectWristBtnClicked(self):
        try:
            self.rigger.CollectSelectionAsWrist()
            self.wristLineEdit.setText(self.rigger.wristJnt)
        except HandRiggerException as e:
            QMessageBox.critical(self, "Failed to collect the wrist joint", f"{e}")

    def CtrlSizeValueChanged(self, newValue):
        self.rigger.controllerSize = newValue

    def BendAxisChanged(self, newAxis):
        self.rigger.bendAxis = newAxis

    def SpreadAxisChanged(self, newAxis):
        self.rigger.spreadAxis = newAxis

    def InvertBendToggled(self, checked):
        self.rigger.invertBend = checked

    def RigBtnClicked(self):
        try:
            self.rigger.nameBase = self.nameBaseLineEdit.text()
            self.rigger.RigHand()
        except HandRiggerException as e:
            QMessageBox.critical(self, "Failed to rig the hand", f"{e}")

    def GetWidgetHash(self):
        return "82cba722687f9cb48774bc8ebc699d9004f6839e76fe1ce1fdc5f7dd89454ecd"

HandRiggerWidget().show()
