# Platform Builder – User Survey

This survey evaluates the usability of Platform Builder and its usefulness for defining and comparing business models in electricity markets** (e.g. Local Electricity Markets, energy communities, market clearing mechanisms).

- **Time needed:** about 15–20 minutes.
- **Before answering:** please complete the tasks in Section 2 using the [User Guide](https://github.com/JCGCosta/PlatformBuilder/wiki).
- **Privacy:** answers are used only for research purposes and reported in aggregate. Do not include your name or any personal data. Participation is voluntary and you may stop at any time.

> **How to answer:** mark the option with `[x]`. Scales: **1 = Strongly disagree, 2 = Disagree, 3 = Neutral, 4 = Agree, 5 = Strongly agree**.

---

## 1. Participant profile

**1.1 Which best describes your background?**
- [ ] Electrical / energy engineering
- [ ] Computer science / software engineering
- [ ] Economics / market design / regulation
- [ ] Energy sector professional (utility, aggregator, operator)
- [ ] Researcher / academic
- [ ] Student
- [ ] Other: ______________________

**1.2 Years of experience in the electricity / energy sector**
- [ ] None  - [ ] < 2  - [ ] 2–5  - [ ] 6–10  - [ ] > 10

**1.3 Programming experience (Python)**
- [ ] None  - [ ] Basic  - [ ] Intermediate  - [ ] Advanced

**1.4 Familiarity with ontologies / semantic web (OWL, RDF, Turtle `.ttl`)**
- [ ] None  - [ ] Basic  - [ ] Intermediate  - [ ] Advanced

**1.5 Experience with market simulation or optimization tools (e.g. energy community simulators, market clearing models)**
- [ ] None  - [ ] Basic  - [ ] Intermediate  - [ ] Advanced

**1.6 Have you used visual / node-based tools before (e.g. Node-RED, KNIME, Simulink, Blender nodes)?**
- [ ] Yes  - [ ] No

**1.7 Which operating system did you use?**
- [ ] Windows  - [ ] Linux  - [ ] macOS (from source)

**1.8 Which mode(s) did you use?**
- [ ] User mode only  - [ ] Admin mode only  - [ ] Both

---

## 2. Tasks performed

Mark the tasks you completed and how it went.

| # | Task | Completed without help | Completed with help | Could not complete | Time (min) |
|---|------|:---:|:---:|:---:|:---:|
| T1 | Install the platform and open it | [ ] | [ ] | [ ] | |
| T2 | Create a new project and save it | [ ] | [ ] | [ ] | |
| T3 | Load a concept package | [ ] | [ ] | [ ] | |
| T4 | Drag concepts to the canvas and connect them into a pipeline | [ ] | [ ] | [ ] | |
| T5 | Attach UI objects (Graph, Table, Text, Image) to outputs | [ ] | [ ] | [ ] | |
| T6 | Configure the generated UI (title, footer, sidebar) | [ ] | [ ] | [ ] | |
| T7 | Press RUN, fill in the inputs and execute a pipeline in the web UI | [ ] | [ ] | [ ] | |
| T8 | Interpret the results (graphs, tables, text, images) | [ ] | [ ] | [ ] | |
| T9 | *(Admin)* Create a new concept (`.ttl` + `.py`) and use it in a pipeline | [ ] | [ ] | [ ] | |
| T10 | Compare two business models / mechanisms using the platform | [ ] | [ ] | [ ] | |

**2.1 Which task was the most difficult, and why?**

> ___________________________________________________________

---

## 3. System Usability Scale (SUS)

Rate each statement (1 = Strongly disagree … 5 = Strongly agree).

| # | Statement | 1 | 2 | 3 | 4 | 5 |
|---|-----------|:-:|:-:|:-:|:-:|:-:|
| S1 | I think that I would like to use this platform frequently. | [ ] | [ ] | [ ] | [ ] | [ ] |
| S2 | I found the platform unnecessarily complex. | [ ] | [ ] | [ ] | [ ] | [ ] |
| S3 | I thought the platform was easy to use. | [ ] | [ ] | [ ] | [ ] | [ ] |
| S4 | I think that I would need the support of a technical person to be able to use this platform. | [ ] | [ ] | [ ] | [ ] | [ ] |
| S5 | I found the various functions in this platform were well integrated. | [ ] | [ ] | [ ] | [ ] | [ ] |
| S6 | I thought there was too much inconsistency in this platform. | [ ] | [ ] | [ ] | [ ] | [ ] |
| S7 | I would imagine that most people would learn to use this platform very quickly. | [ ] | [ ] | [ ] | [ ] | [ ] |
| S8 | I found the platform very cumbersome to use. | [ ] | [ ] | [ ] | [ ] | [ ] |
| S9 | I felt very confident using the platform. | [ ] | [ ] | [ ] | [ ] | [ ] |
| S10 | I needed to learn a lot of things before I could get going with this platform. | [ ] | [ ] | [ ] | [ ] | [ ] |

<details>
<summary>Scoring (for the researcher)</summary>

For odd items (S1, S3, S5, S7, S9) contribute `score − 1`; for even items (S2, S4, S6, S8, S10) contribute `5 − score`. Sum the 10 contributions and multiply by **2.5** → SUS score 0–100 (≈ 68 is the average benchmark).
</details>

---

## 4. Usability of specific features

Rate each statement (1–5), or mark **N/A** if you did not use that feature.

### 4.1 Installation and projects

| Statement | 1 | 2 | 3 | 4 | 5 | N/A |
|-----------|:-:|:-:|:-:|:-:|:-:|:-:|
| The installation was simple and without problems. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| Creating, saving and loading a project is intuitive. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| I understood what the project folder (`.pbproj`, `concept_packages/`) contains. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |

### 4.2 Concepts, packages and the canvas

| Statement | 1 | 2 | 3 | 4 | 5 | N/A |
|-----------|:-:|:-:|:-:|:-:|:-:|:-:|
| The idea of a *concept* and a *package* is clear. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| Loading a package and finding concepts in the toolbox is easy. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| Drag and drop of concepts onto the canvas works as expected. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| Connecting outputs to inputs is intuitive. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| The port colours and type checks helped me avoid errors. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| The canvas controls (zoom, pan, undo/redo, copy/paste) are adequate. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |

### 4.3 Generated platform (API and web UI)

| Statement | 1 | 2 | 3 | 4 | 5 | N/A |
|-----------|:-:|:-:|:-:|:-:|:-:|:-:|
| Generating and running the platform with RUN is straightforward. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| The Output Console (terminal) gave me useful feedback. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| The web UI asks only for the inputs I expected. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| The results (Graph, Table, Text, Image) are easy to read and interpret. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| The UI configuration options are sufficient to customise the platform. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| Error messages were clear and helped me fix the problem. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |

### 4.4 Admin mode *(answer only if you created or edited concepts)*

| Statement | 1 | 2 | 3 | 4 | 5 | N/A |
|-----------|:-:|:-:|:-:|:-:|:-:|:-:|
| Creating a concept from the template is easy. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| Describing inputs and outputs in the `.ttl` is understandable. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| Writing the Python function that receives `data.params` is straightforward. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| The built-in editor is adequate for this work. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |

### 4.5 Documentation

| Statement | 1 | 2 | 3 | 4 | 5 | N/A |
|-----------|:-:|:-:|:-:|:-:|:-:|:-:|
| The wiki / user guide was clear and sufficient. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| The screenshots helped me follow the steps. | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |

**4.6 Did the platform ever behave in a way you did not expect (crash, freeze, wrong result)? Please describe.**

> ___________________________________________________________

---

## 5. Implications for business model definition in electricity markets

In this survey, a **business model** is a pipeline of concepts, for example *a simulator or data source → a market clearing mechanism → indicators and results*.

### 5.1 Usefulness

| Statement | 1 | 2 | 3 | 4 | 5 |
|-----------|:-:|:-:|:-:|:-:|:-:|
| Composing market components visually helps me define a business model more quickly than writing code. | [ ] | [ ] | [ ] | [ ] | [ ] |
| The platform makes the structure of a market business model (data, mechanism, outputs) easier to understand. | [ ] | [ ] | [ ] | [ ] | [ ] |
| Reusing concepts (simulators, mechanisms, indicators) across pipelines saves effort. | [ ] | [ ] | [ ] | [ ] | [ ] |
| The platform makes it easier to **compare** alternative market mechanisms under the same data and conditions. | [ ] | [ ] | [ ] | [ ] | [ ] |
| The platform lets me test new market designs without needing programming skills. | [ ] | [ ] | [ ] | [ ] | [ ] |
| The results shown (costs, savings, energy exchanged, self-consumption, etc.) are adequate to evaluate a business model. | [ ] | [ ] | [ ] | [ ] | [ ] |
| The platform supports transparent and reproducible analyses of market models. | [ ] | [ ] | [ ] | [ ] | [ ] |
| I trust the results produced through the platform. | [ ] | [ ] | [ ] | [ ] | [ ] |

### 5.2 Intended use

**5.2.1 For which purposes would you use this platform? (select all that apply)**
- [ ] Prototyping new market mechanisms / business models
- [ ] Comparing existing mechanisms (e.g. peer-to-peer vs. supply-demand vs. time-of-use tariffs)
- [ ] Assessing the benefits of an energy community / local electricity market
- [ ] Supporting regulatory or policy analysis
- [ ] Teaching / training
- [ ] Demonstrating results to stakeholders or decision makers
- [ ] Research and publication
- [ ] None of the above
- [ ] Other: ______________________

**5.2.2 Who in your organisation / field would benefit most?**
- [ ] Market designers / regulators  - [ ] Energy community managers  - [ ] Aggregators / retailers
- [ ] Network operators  - [ ] Researchers  - [ ] Students  - [ ] Other: ______________

**5.2.3 Which kinds of components would you most like to be available as concepts? (select all that apply)**
- [ ] Load / generation simulators  - [ ] Real data connectors (smart meters, market data, grid data)
- [ ] Market clearing mechanisms  - [ ] Pricing / tariff models  - [ ] Network constraints / grid models
- [ ] Storage / flexibility / EV models  - [ ] Optimization algorithms  - [ ] Economic and efficiency indicators
- [ ] Other: ______________________

### 5.3 Barriers and risks

**5.3.1 What would prevent you from adopting the platform? (select all that apply)**
- [ ] Need to learn ontologies / `.ttl`  - [ ] Need to write Python code  - [ ] Lack of available concepts for my use case
- [ ] Trust in simulated results  - [ ] Data availability / privacy  - [ ] Performance with large datasets
- [ ] Integration with my existing tools  - [ ] Installation / maintenance  - [ ] Nothing
- [ ] Other: ______________________

**5.3.2 Does having to define a business model as a pipeline of connected concepts change how you think about market design? How?**

> ___________________________________________________________

**5.3.3 Which important aspects of electricity market business models cannot yet be expressed with the platform?**

> ___________________________________________________________

---

## 6. Overall evaluation

**6.1 Overall, how satisfied are you with the platform?**
- [ ] 1 – Very dissatisfied  - [ ] 2  - [ ] 3  - [ ] 4  - [ ] 5 – Very satisfied

**6.2 How likely are you to recommend it to a colleague? (0 = not at all, 10 = extremely likely)**
- [ ] 0  - [ ] 1  - [ ] 2  - [ ] 3  - [ ] 4  - [ ] 5  - [ ] 6  - [ ] 7  - [ ] 8  - [ ] 9  - [ ] 10

**6.3 What did you like most?**

> ___________________________________________________________

**6.4 What should be improved first?**

> ___________________________________________________________

**6.5 Which features are missing?**

> ___________________________________________________________

**6.6 Any other comments?**

> ___________________________________________________________

---

**Thank you for your feedback!**
