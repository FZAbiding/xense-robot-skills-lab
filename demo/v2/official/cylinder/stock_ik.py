import numpy as np, mujoco as mj
from pathlib import Path
from scipy.spatial.transform import Rotation as R
from scipy.optimize import least_squares
import xml.etree.ElementTree as ET

xml = Path(__file__).resolve().parents[4] / "artifacts/unitree-official/g1d-dex1-preview.xml"
tree = ET.parse(xml)
tree.find("compiler").set("meshdir", str(xml.parent / "unitree_ros/robots/g1_d_description"))
ET.SubElement(
    tree.find(".//body[@name='left_wrist_yaw_link']"), "site", name="tool", pos=".154 0 0"
)
m = mj.MjModel.from_xml_string(ET.tostring(tree.getroot(), encoding="unicode"))
d = mj.MjData(m)
n = "shoulder_pitch shoulder_roll shoulder_yaw elbow wrist_roll wrist_pitch wrist_yaw".split()
j = [m.joint("left_" + i + "_joint") for i in n]
q = [i.qposadr[0] for i in j]
b = np.array([i.range for i in j]).T
site = m.site("tool").id


def solve(xyz, init, orient):
    def fun(x):
        d.qpos[q] = x
        mj.mj_forward(m, d)
        return np.r_[
            d.site_xpos[site] - xyz,
            0.16 * R.from_matrix(d.site_xmat[site].reshape(3, 3) @ orient.T).as_rotvec(),
        ]

    a = least_squares(fun, np.clip(init, *b), bounds=b, max_nfev=120)
    return a.x, np.linalg.norm(a.fun[:3])
