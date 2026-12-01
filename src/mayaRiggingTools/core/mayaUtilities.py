import maya.cmds as mc
import maya.mel as mel
from maya.OpenMaya import MVector

def GetParent(objectToGetParent):
    parent = mc.listRelatives(objectToGetParent, p=True)
    if not parent or len(parent) == 0:
        return None

    return parent[0]

def CreateFKCircleControllerForJnt(jnt, size=10):
    ctrlName = "ac_fk_" + jnt
    mc.circle(n=ctrlName, r=size, nr=(1,0,0))
    
    ctrlGrp = ctrlName + "_grp"
    mc.group(n=ctrlGrp)
    mc.matchTransform(ctrlGrp, jnt)
    mc.orientConstraint(ctrlName, jnt)

    return ctrlName, ctrlGrp

def CreateFKCircleControllerWithDrivenGrpForJnt(jnt, size=10):
    # hierarchy: ctrlGrp (offset, matches the joint) > drivenGrp (rotated by global controls) > ctrl (animator control)
    # this lets global attributes rotate the controller while the animator can still rotate the ctrl on top of it.
    ctrlName = "ac_fk_" + jnt
    mc.circle(n=ctrlName, r=size, nr=(1,0,0))

    drivenGrp = ctrlName + "_driven"
    mc.group(ctrlName, n=drivenGrp)

    ctrlGrp = ctrlName + "_grp"
    mc.group(drivenGrp, n=ctrlGrp)
    mc.matchTransform(ctrlGrp, jnt)
    mc.orientConstraint(ctrlName, jnt)

    return ctrlName, drivenGrp, ctrlGrp

def LockAndHideTransforms(obj):
    for attr in ["tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"]:
        mc.setAttr(f"{obj}.{attr}", lock=True, channelBox=False, k=False)

def GetChildJnts(jnt):
    return mc.listRelatives(jnt, c=True, type="joint") or []

def CreateIkBoxControllerForJnt(jnt, size=10):
    boxName = "ac_ik_" + jnt
    boxName = CreateBox(boxName, size)
    boxGrpName = boxName + "_grp"
    mc.group(boxName, n=boxGrpName)
    mc.matchTransform(boxGrpName, jnt)

    return boxName, boxGrpName


def CreateBox(name, size):
    mel.eval(f"curve -n {name} -d 1 -p 0.5 0.5 0.5 -p 0.5 0.5 -0.5 -p -0.5 0.5 -0.5 -p -0.5 0.5 0.5 -p 0.5 0.5 0.5 -p 0.5 -0.5 0.5 -p -0.5 -0.5 0.5 -p -0.5 0.5 0.5 -p -0.5 0.5 -0.5 -p -0.5 -0.5 -0.5 -p -0.5 -0.5 0.5 -p -0.5 -0.5 -0.5 -p 0.5 -0.5 -0.5 -p 0.5 0.5 -0.5 -p 0.5 -0.5 -0.5 -p 0.5 -0.5 0.5 -k 0 -k 1 -k 2 -k 3 -k 4 -k 5 -k 6 -k 7 -k 8 -k 9 -k 10 -k 11 -k 12 -k 13 -k 14 -k 15;")

    mc.setAttr(f"{name}.scale", size, size, size, type="double3")

    # this is freezed transformation
    mc.makeIdentity(name, apply=True)
    return name


def CreatePlus(name, size):
    mel.eval(f"curve -n {name} -d 1 -p -1 1 0 -p -1 3 0 -p 1 3 0 -p 1 1 0 -p 3 1 0 -p 3 -1 0 -p 1 -1 0 -p 1 -3 0 -p -1 -3 0 -p -1 -1 0 -p -3 -1 0 -p -3 1 0 -p -1 1 0 -k 0 -k 1 -k 2 -k 3 -k 4 -k 5 -k 6 -k 7 -k 8 -k 9 -k 10 -k 11 -k 12;")

    mc.setAttr(f"{name}.scale", size, size, size, type="double3")

    # this is freezed transformation
    mc.makeIdentity(name, apply=True)
    return name


def SetCtrlLineWidth(ctrl, width):
    # lineWidth lives on the curve shape, locators don't have it so we skip them
    for shape in mc.listRelatives(ctrl, s=True, f=True) or []:
        if mc.attributeQuery("lineWidth", node=shape, exists=True):
            mc.setAttr(f"{shape}.lineWidth", width)


def SetCtrlColor(ctrl, color):
    # color is (r, g, b), each value from 0 to 1
    for shape in mc.listRelatives(ctrl, s=True, f=True) or []:
        mc.setAttr(f"{shape}.overrideEnabled", 1)
        mc.setAttr(f"{shape}.overrideRGBColors", 1)
        mc.setAttr(f"{shape}.overrideColorRGB", color[0], color[1], color[2], type="double3")


def GetPosAsMVec(Object)->MVector:
    # q means we are querying, t means we query translate, ws means world space.
    positions = mc.xform(Object, q=True, t=True, ws=True) # returns [x, y, z] where x, y, z, is the x, y, z tranlsation
    return MVector(positions[0], positions[1], positions[2])


def PrintVec(vec: MVector):
    print(f"<{vec.x},{vec.y},{vec.z}>")


def SetPosToMVec(Object, vec: MVector):
    mc.xform(Object, t=(vec.x, vec.y, vec.z), ws=True) 