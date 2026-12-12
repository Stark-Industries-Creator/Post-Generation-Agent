import os
import random
from pathlib import Path
from typing import Literal, TypedDict
from langgraph.prebuilt import ToolNode
from dotenv import load_dotenv
from langgraph.graph import StateGraph, END
from PIL import Image, ImageDraw
import json
 
from langchain_tavily import TavilySearch
from langchain.messages import ToolCall,ToolMessage
load_dotenv()

MAX_ATTEMPTS = 3
MAX_CAPTION_LEN = 2200
MAX_HASHTAGS = 15
BANNED_WORDS = {"guaranteed", "free money", "click here"}
tool = TavilySearch(
    max_results=5,
    topic="general",
    # include_answer=False,
    # include_raw_content=False,
    include_images=True,
    # include_image_descriptions=False,
    # search_depth="basic",
    # time_range="day",
    # include_domains=None,
    # exclude_domains=None
)

class PostState(TypedDict, total=False):
    topic: str
    caption: str
    hashtags: list[str]
    image_path: str
    feedback: str
    attempts: int
    approved: bool
    posted: bool
    result: str
    tool_calls:list[ToolCall]
    images:list[str]


# ---------- helpers ----------
def call_llm(topic: str, feedback: str) -> tuple[str, list[str],list[ToolCall]]:
    """Return (caption, hashtags). Uses Claude if a key exists, else a template."""
    if os.getenv("GOOGLE_API_KEY"):
        from langchain_google_genai import ChatGoogleGenerativeAI
        client = ChatGoogleGenerativeAI(model="gemini-3.5-flash")
        llm_with_tools = client.bind_tools([tool])
        prompt = (
            f"Write an Instagram caption about: {topic}.\n"
            f"Then on a new line starting with HASHTAGS: give 5-8 hashtags.\n"
        )
        if feedback:
            prompt += f"Fix these problems from the last draft: {feedback}\n"
        msg = llm_with_tools.invoke(
            input=[{"role":"system", "content": "You are professional Instagram Influencer, Generate High Impact Instagram Posts and it must be 5 to 10 sentences with hastags\n Use Tavily Search Tool for fetching facts and Images for the Post."},{"role": "user", "content": prompt}],
        )
        print("tool_calls",msg.tool_calls)
        if msg.tool_calls:
            return '',[],msg.tool_calls
        text = msg.content[0]['text']
        print(text)
        caption, _, tags = text.partition("HASHTAGS:")
        hashtags = [t for t in tags.split() if t.startswith("#")]
        return caption.strip(), hashtags, msg.tool_calls

    # offline fallback so the project always runs
    caption = f"Exploring {topic} today. What do you think?"
    hashtags = ["#python", "#ai", "#" + topic.replace(" ", "").lower()]
    return caption, hashtags


def make_image(topic: str, path: str = "output/post.jpg") -> str:
    Path(path).parent.mkdir(exist_ok=True)
    img = Image.new("RGB", (1080, 1080))
    draw = ImageDraw.Draw(img)
    for y in range(1080):  # simple vertical gradient
        draw.line([(0, y), (1080, y)], fill=(40, 60 + y // 8, 160))
    draw.text((80, 500), topic, fill="white")
    img.save(path, "JPEG", quality=90)
    return path


# ---------- nodes ----------
def generate_node(state: PostState) -> PostState:
    caption, hashtags,tool_calls = call_llm(state["topic"], state.get("feedback", ""))
    image_path = state.get("image_path") or make_image(state["topic"])
    return {
        "caption": caption,
        "hashtags": hashtags,
        "image_path": image_path,
        "attempts": state.get("attempts", 0) + 1,
        "tool_calls":tool_calls
    }

def should_continue(state: PostState) -> Literal["tool_node", '__end__']:
    """Decide if we should continue the loop or stop based upon whether the LLM made a tool call"""

    tool_calls = state['tool_calls']

    # If the LLM makes a tool call, then perform an action
    if len(tool_calls)>0:
        return "tool_node"

    # Otherwise, we stop (reply to the user)
    return END


def review_node(state: PostState) -> PostState:
    problems = []
    full_text = state["caption"] + " " + " ".join(state["hashtags"])

    if not state["caption"].strip():
        problems.append("caption is empty")
    if len(full_text) > MAX_CAPTION_LEN:
        problems.append("caption plus hashtags exceeds 2200 characters")
    if len(state["hashtags"]) > MAX_HASHTAGS:
        problems.append(f"use at most {MAX_HASHTAGS} hashtags")
    if not state["hashtags"]:
        problems.append("add at least one hashtag")
    for word in BANNED_WORDS:
        if word in full_text.lower():
            problems.append(f"remove banned phrase '{word}'")
    if not Path(state["image_path"]).exists():
        problems.append("image file is missing")

    if problems:
        return {"approved": False, "feedback": "; ".join(problems)}

    # human approval gate
    if os.getenv("REQUIRE_HUMAN_APPROVAL", "true").lower() == "true":
        print("\n--- DRAFT ---")
        print(state["caption"])
        print(" ".join(state["hashtags"]))
        print("Image:", state["image_path"])
        answer = input("Post this? (y/n): ").strip().lower()
        if answer != "y":
            return {"approved": False, "feedback": "human reviewer rejected the draft"}

    return {"approved": True, "feedback": ""}


def post_node(state: PostState) -> PostState:
    full_caption = state["caption"] + "\n\n" + " ".join(state["hashtags"])

    if os.getenv("DRY_RUN", "true").lower() == "true":
        print("[DRY RUN] Would post:\n", full_caption)
        return {"posted": False, "result": "dry-run: nothing sent to Instagram"}

    from instagram_client import get_client, post_photo
    cl = get_client(os.environ["IG_USERNAME"], os.environ["IG_PASSWORD"])
    media = post_photo(cl, state["image_path"], full_caption)
    return {"posted": True, "result": f"posted media pk={media.pk}"}


def give_up_node(state: PostState) -> PostState:
    return {"posted": False, "result": f"gave up after {state['attempts']} attempts: {state['feedback']}"}


# ---------- routing ----------
def route_after_review(state: PostState) -> str:
    if state["approved"]:
        return "post"
    if state["attempts"] >= MAX_ATTEMPTS:
        return "give_up"
    return "generate"

def tool_node(state:PostState) -> PostState:
    tool_calls = state['tool_calls']
    for tool_call in tool_calls:
        if tool_call["name"] ==tool.name:
            toolMsg:ToolMessage = tool.invoke(tool_call)  
            print(toolMsg)
            content = json.loads(toolMsg.content)
            print(content)
            images =  content["images"]
            print(images)
            return {"images":images}
            
            

def build_graph():
    g = StateGraph(PostState)
    g.add_node("generate", generate_node)
    g.add_node("tool_node", tool_node)
    g.add_node("review", review_node)
    g.add_node("post", post_node)
    g.add_node("give_up", give_up_node)

    g.set_entry_point("generate")
    g.add_edge("generate", "review")
    g.add_conditional_edges("review", route_after_review,
                            {"post": "post", "generate": "generate", "give_up": "give_up"})
    g.add_conditional_edges("generate",should_continue,["tool_node", "__end__"])
    g.add_edge("post", END)
    g.add_edge("give_up", END)
    return g.compile()