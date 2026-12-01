import importlib
import mayaRiggingTools.core.mayaUtilities
importlib.reload(mayaRiggingTools.core.mayaUtilities)

from mayaRiggingTools.core.mayaWidget import QMayaWidget
from mayaRiggingTools.core.mayaUtilities import (GetParent,
                                                CreateFKCircleControllerForJnt,
                                                CreateIkBoxControllerForJnt,
                                                CreatePlus,
                                                GetPosAsMVec,
                                                PrintVec,
                                                SetPosToMVec,
                                                SetCtrlLineWidth,
                                                SetCtrlColor
                                                )
from PySide6.QtWidgets import (QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QMessageBox, QDoubleSpinBox,
                               QSlider, QComboBox, QColorDialog)
from PySide6.QtGui import QRegularExpressionValidator, QColor
from PySide6.QtCore import Qt

import maya.cmds as mc
from maya.OpenMaya import MVector

class LimbRiggerException(Exception):
    pass

class LimbRigger:
    def __init__(self):
        self.nameBase = None
        self.rootJnt = None
        self.midJnt = None
        self.endJnt = None
        self.controllerSize = 10
        self.controllerThickness = 2
        self.controllerColor = (1.0, 1.0, 0.0) # (r, g, b) from 0 to 1

    def CollectSelectionAsJnts(self):
        selection = mc.ls(sl=True)
        if not selection or len(selection) != 3: 
            raise LimbRiggerException(f"{selection} is the wrong selection, please select the root, midle, and end joint of the limb")

        for selected in selection:
            if mc.objectType(selected) != "joint":
                raise LimbRiggerException(f"{selected} is not a joint, please select the root, midle, and end joint of the limb")

        if GetParent(selection[2]) != selection[1] or GetParent(selection[1]) != selection[0]:
            raise LimbRiggerException(f"seleted joints are not a limb chain: {selection}")

        self.rootJnt = selection[0]
        self.midJnt = selection[1]
        self.endJnt = selection[2]


    def RigLimb(self):
        endCtrl, endCtrlGrp = CreateFKCircleControllerForJnt(self.endJnt, self.controllerSize)
        midCtrl, midCtrlGrp = CreateFKCircleControllerForJnt(self.midJnt, self.controllerSize)
        rootCtrl, rootCtrlGrp = CreateFKCircleControllerForJnt(self.rootJnt, self.controllerSize)

        # make the fk work.
        mc.parent(endCtrlGrp, midCtrl)
        mc.parent(midCtrlGrp, rootCtrl)

        ikEndCtrl, ikEndCtrlGrp = CreateIkBoxControllerForJnt(self.endJnt, self.controllerSize)


        ikHandleName = f"ikHandle_{self.nameBase}"
        mc.ikHandle(n=ikHandleName, sj=self.rootJnt, ee=self.endJnt, sol="ikRPsolver")

        rootJntPos = GetPosAsMVec(self.rootJnt)
        endJntPos = GetPosAsMVec(self.endJnt)
        poleVectorValues = mc.getAttr(f"{ikHandleName}.poleVector")[0]
        poleVector = MVector(poleVectorValues[0], poleVectorValues[1], poleVectorValues[2])
        poleVector.normalize()

        PrintVec(rootJntPos)
        PrintVec(endJntPos)
        PrintVec(poleVector)

        rootToEndVec: MVector = endJntPos - rootJntPos
        limbLength = rootToEndVec.length()

        poleVectorCtrlPos = rootJntPos + rootToEndVec/2.0 + poleVector * limbLength

        ikMidCtrl = f"ac_ik_{self.midJnt}"
        mc.spaceLocator(n=ikMidCtrl)

        ikMidCtrlGrp = f"{ikMidCtrl}_grp"
        mc.group(ikMidCtrl, n=ikMidCtrlGrp)

        SetPosToMVec(ikMidCtrlGrp, poleVectorCtrlPos)
        mc.poleVectorConstraint(ikMidCtrl, ikHandleName)

        mc.parent(ikHandleName, ikEndCtrl)

        # the plus shape is ~6 units wide at scale 1, keep it proportional to the other controllers
        ikfkBlendCtrl = CreatePlus(self.nameBase + "_ikfk_blend", self.controllerSize / 10.0)
        ikfkBlendCtrlGrp = f"{ikfkBlendCtrl}_grp"
        mc.group(ikfkBlendCtrl, n=ikfkBlendCtrlGrp)
        ikfkBlendPos = rootJntPos + MVector(rootJntPos.x, 0, 0)
        SetPosToMVec(ikfkBlendCtrlGrp, ikfkBlendPos)

        ikfkBlendAttrName = "ikfk_blend"
        mc.addAttr(ikfkBlendCtrl, ln=ikfkBlendAttrName, k=True, min=0, max=1, at="double")
        ikfkBlendAttr = f"{ikfkBlendCtrl}.{ikfkBlendAttrName}"

        mc.setAttr(f"{ikfkBlendCtrl}.tx", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.ty", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.tz", lock=True, channelBox=False, k=False)

        mc.setAttr(f"{ikfkBlendCtrl}.sx", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.sy", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.sz", lock=True, channelBox=False, k=False)

        mc.setAttr(f"{ikfkBlendCtrl}.rx", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.ry", lock=True, channelBox=False, k=False)
        mc.setAttr(f"{ikfkBlendCtrl}.rz", lock=True, channelBox=False, k=False)

        mc.setAttr(f"{ikfkBlendCtrl}.v", lock=True, channelBox=False, k=False)

        endOrientConstraint = mc.orientConstraint(ikEndCtrl, self.endJnt)[0]

        mc.expression(s=f"{ikHandleName}.ikBlend={ikfkBlendAttr};")
        mc.expression(s=f"{ikEndCtrlGrp}.v={ikfkBlendAttr};")
        mc.expression(s=f"{ikMidCtrlGrp}.v={ikfkBlendAttr};")

        # finish the rest of the rig:
        # 1, control the fk visibility with expression, you only need one line to do this
        mc.expression(s=f"{rootCtrlGrp}.v=1-{ikfkBlendAttr};")

        # 2, control the ikfk blend for the wrist rotation with expression, should be 2 lines, each controls one of the weight on the orient constraint
        mc.expression(s=f"{endOrientConstraint}.{endCtrl}W0=1-{ikfkBlendAttr};")
        mc.expression(s=f"{endOrientConstraint}.{ikEndCtrl}W1={ikfkBlendAttr};")

        # 3, group everything into a group with the name self.nameBase+"_rig_grp"
        mc.group(rootCtrlGrp, ikEndCtrlGrp, ikMidCtrlGrp, ikfkBlendCtrlGrp, n=self.nameBase + "_rig_grp")

        # apply the thickness and color to all the controllers
        for ctrl in [rootCtrl, midCtrl, endCtrl, ikEndCtrl, ikMidCtrl, ikfkBlendCtrl]:
            SetCtrlLineWidth(ctrl, self.controllerThickness)
            SetCtrlColor(ctrl, self.controllerColor)
        


class LimbRiggerWidget(QMayaWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Limb Rigger")

        self.rigger = LimbRigger()

        masterLayout = QVBoxLayout() 
        self.setLayout(masterLayout)

        masterLayout.addWidget(QLabel("Please Select the root, middle, and end joint of the limb:"))

        jntInfoLayout = QHBoxLayout()
        masterLayout.addLayout(jntInfoLayout)
        jntInfoLayout.addWidget(QLabel("Joints:"))
        self.jntSelectionLineEdit = QLineEdit()
        self.jntSelectionLineEdit.setReadOnly(True)
        jntInfoLayout.addWidget(self.jntSelectionLineEdit)
        collectJntNameBtn = QPushButton("<<<") 
        collectJntNameBtn.clicked.connect(self.CollectJntNameBtnClicked)
        jntInfoLayout.addWidget(collectJntNameBtn)

        rigInfoLayout = QHBoxLayout()
        masterLayout.addLayout(rigInfoLayout)
        rigInfoLayout.addWidget(QLabel("name base:"))
        self.nameBaseLineEdit = QLineEdit()
        self.nameBaseLineEdit.setValidator(QRegularExpressionValidator("[a-zA-Z_]+[0-9]*"))
        rigInfoLayout.addWidget(self.nameBaseLineEdit)

        ctrlSizeLayout = QHBoxLayout()
        masterLayout.addLayout(ctrlSizeLayout)
        ctrlSizeLayout.addWidget(QLabel("controller size:"))
        self.ctrlSizeSpinBox = QDoubleSpinBox()
        self.ctrlSizeSpinBox.setRange(0.1, 1000)
        self.ctrlSizeSpinBox.setSingleStep(1)
        self.ctrlSizeSpinBox.setValue(self.rigger.controllerSize)
        self.ctrlSizeSpinBox.valueChanged.connect(self.CtrlSizeValueChanged)
        ctrlSizeLayout.addWidget(self.ctrlSizeSpinBox)

        # thickness: a slider plus a label that displays the current value
        ctrlThicknessLayout = QHBoxLayout()
        masterLayout.addLayout(ctrlThicknessLayout)
        ctrlThicknessLayout.addWidget(QLabel("controller thickness:"))
        self.ctrlThicknessSlider = QSlider(Qt.Orientation.Horizontal)
        self.ctrlThicknessSlider.setRange(1, 10)
        self.ctrlThicknessSlider.setValue(self.rigger.controllerThickness)
        self.ctrlThicknessSlider.valueChanged.connect(self.CtrlThicknessValueChanged)
        ctrlThicknessLayout.addWidget(self.ctrlThicknessSlider)
        self.ctrlThicknessLabel = QLabel(str(self.rigger.controllerThickness))
        ctrlThicknessLayout.addWidget(self.ctrlThicknessLabel)

        # color: a dropdown of preset colors, or a color editor for a custom color
        self.colorPresets = {
            "Yellow": QColor(255, 255, 0),
            "Red": QColor(255, 0, 0),
            "Blue": QColor(0, 0, 255),
            "Green": QColor(0, 255, 0),
            "Cyan": QColor(0, 255, 255),
            "Magenta": QColor(255, 0, 255),
            "Orange": QColor(255, 128, 0),
            "White": QColor(255, 255, 255),
        }
        self.customColorItemName = "Custom"

        ctrlColorLayout = QHBoxLayout()
        masterLayout.addLayout(ctrlColorLayout)
        ctrlColorLayout.addWidget(QLabel("controller color:"))
        self.ctrlColorComboBox = QComboBox()
        self.ctrlColorComboBox.addItems(list(self.colorPresets.keys()))
        self.ctrlColorComboBox.currentTextChanged.connect(self.CtrlColorPresetChanged)
        ctrlColorLayout.addWidget(self.ctrlColorComboBox)
        self.ctrlColorPickBtn = QPushButton("Pick...")
        self.ctrlColorPickBtn.clicked.connect(self.CtrlColorPickBtnClicked)
        ctrlColorLayout.addWidget(self.ctrlColorPickBtn)
        self.SetCtrlColor(self.colorPresets["Yellow"])

        rigBtn = QPushButton("Rig Limb")
        rigBtn.clicked.connect(self.RigBtnClicked)
        masterLayout.addWidget(rigBtn)

    def CtrlSizeValueChanged(self, newValue):
        self.rigger.controllerSize = newValue

    def CtrlThicknessValueChanged(self, newValue):
        self.rigger.controllerThickness = newValue
        self.ctrlThicknessLabel.setText(str(newValue))

    def CtrlColorPresetChanged(self, presetName):
        if presetName in self.colorPresets:
            self.SetCtrlColor(self.colorPresets[presetName])

    def CtrlColorPickBtnClicked(self):
        currentColor = QColor.fromRgbF(*self.rigger.controllerColor)
        pickedColor = QColorDialog.getColor(currentColor, self, "Pick Controller Color")
        if not pickedColor.isValid(): # the user canceled the dialog
            return

        # show "Custom" in the dropdown, without triggering a preset change
        if self.ctrlColorComboBox.findText(self.customColorItemName) == -1:
            self.ctrlColorComboBox.addItem(self.customColorItemName)
        self.ctrlColorComboBox.blockSignals(True)
        self.ctrlColorComboBox.setCurrentText(self.customColorItemName)
        self.ctrlColorComboBox.blockSignals(False)

        self.SetCtrlColor(pickedColor)

    def SetCtrlColor(self, color: QColor):
        self.rigger.controllerColor = (color.redF(), color.greenF(), color.blueF())
        # show the current color on the pick button as a swatch
        self.ctrlColorPickBtn.setStyleSheet(f"background-color: {color.name()};")

    def RigBtnClicked(self):
        try:
            self.rigger.nameBase = self.nameBaseLineEdit.text()
            self.rigger.RigLimb()
        except LimbRiggerException as e:
            QMessageBox.critical(self, "Failed to rig the limb", f"{e}") 


    def CollectJntNameBtnClicked(self):
        try:
            self.rigger.CollectSelectionAsJnts()
            self.jntSelectionLineEdit.setText(f"{self.rigger.rootJnt},{self.rigger.midJnt},{self.rigger.endJnt}")
        except LimbRiggerException as e:
            QMessageBox.critical(self, "Failed to collection Joints", f"{e}") 

    def GetWidgetHash(self):
        return "72cba722687f9cb48774bc8ebc699d9004f6839e76fe1ce1fdc5f7dd89454ecc"

LimbRiggerWidget().show()
LimbRiggerWidget().show()
LimbRiggerWidget().show()
LimbRiggerWidget().show()
LimbRiggerWidget().show()
LimbRiggerWidget().show()