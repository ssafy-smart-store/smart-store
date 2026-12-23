from robodk.robolink import RUNMODE_SIMULATE


def pose(item):
    matrix = item.PoseAbs()
    return [matrix[i, j] for i in range(3) for j in range(4)]


class StationReader:
    def __init__(self, link, state):
        self.link = link
        self.state = state
        self.goods = {f"{key}/{half}/{index}": obj
                      for key, shelves in state["stacks"].items()
                      for half, stack in shelves.items()
                      for index, obj in enumerate(stack)}
        self.arms = {a["name"]: a["robot"] for a in state["arms"]}
        self.arms["Dobot"] = state["db"]

    def capture(self, test=None):
        try:
            if self.link.RunMode() != RUNMODE_SIMULATE or self.link.ActiveStation() != self.state["station"]:
                return None
            goods = {key: pose(item) for key, item in self.goods.items()}
            base = pose(self.state["turtle"].f)
            arms = {name: robot.Joints().list() for name, robot in self.arms.items()}
            frames = {name: pose(robot) for name, robot in self.arms.items()}
            if test == "product":
                active = self.state.get("product")
                key = next((k for k, v in self.goods.items() if v is active), next(iter(goods)))
                goods[key][3] += 50
            elif test == "robot":
                arms["Dobot"][0] += 10
            elif test == "missing":
                return None
            tray = [key for key, obj in self.goods.items() if obj.Parent() == self.state["turtle"].f]
            return dict(goods=goods, base=base, arms=arms, frames=frames, tray=tray)
        except Exception:
            return None
