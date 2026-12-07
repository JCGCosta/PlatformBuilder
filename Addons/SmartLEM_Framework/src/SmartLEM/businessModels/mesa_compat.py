class RandomActivation:
    """Minimal Mesa 2-style random scheduler for Mesa 3 installations."""

    def __init__(self, model):
        self.model = model
        self.agents = []
        self.steps = 0
        self.time = 0

    def add(self, agent):
        if agent not in self.agents:
            self.agents.append(agent)

    def step(self):
        agents = list(self.agents)
        self.model.random.shuffle(agents)
        for agent in agents:
            agent.step()
        self.steps += 1
        self.time += 1
