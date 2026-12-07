"""Recognize technology usage from tracked public project files."""

import ast
from collections import defaultdict
import json
from pathlib import PurePosixPath
import re
import tomllib
from xml.etree import ElementTree

# (Display name, skill category, optional badge color)
TECHNOLOGIES = {
    "react": ("React", "Front-end", "12617A"),
    "next": ("Next.js", "Front-end", "151B2B"),
    "vue": ("Vue.js", "Front-end", "186B50"),
    "@angular/core": ("Angular", "Front-end", "9F226E"),
    "svelte": ("Svelte", "Front-end", "A43520"),
    "vite": ("Vite", "Front-end", "5541A5"),
    "tailwindcss": ("Tailwind CSS", "Front-end", "196879"),
    "express": ("Express", "Back-end", "3D4357"),
    "fastapi": ("FastAPI", "Back-end", "136956"),
    "flask": ("Flask", "Back-end", "3D4357"),
    "django": ("Django", "Back-end", "105C40"),
    "spring-boot-starter-web": ("Spring Boot", "Back-end", "326525"),
    "spring-boot-starter": ("Spring Boot", "Back-end", "326525"),
    "actix-web": ("Actix Web", "Back-end", None),
    "rocket": ("Rocket", "Back-end", None),
    "gin-gonic/gin": ("Gin", "Back-end", None),
    "axum": ("Axum", "Back-end", None),
    "torch": ("PyTorch", "AI and machine learning", "9D3628"),
    "tensorflow": ("TensorFlow", "AI and machine learning", "995000"),
    "sklearn": ("scikit-learn", "AI and machine learning", "8A4B18"),
    "scikit-learn": ("scikit-learn", "AI and machine learning", "8A4B18"),
    "cv2": ("OpenCV", "AI and machine learning", "394B9A"),
    "opencv-python": ("OpenCV", "AI and machine learning", "394B9A"),
    "mediapipe": ("MediaPipe", "AI and machine learning", None),
    "transformers": ("Hugging Face Transformers", "AI and machine learning", None),
    "openai": ("OpenAI API", "AI and machine learning", None),
    "google-genai": ("Gemini API", "AI and machine learning", None),
    "google-generativeai": ("Gemini API", "AI and machine learning", None),
    "@google/genai": ("Gemini API", "AI and machine learning", None),
    "@google/generative-ai": ("Gemini API", "AI and machine learning", None),
    "langchain": ("LangChain", "Agentic AI and automation", "14634F"),
    "langchain-core": ("LangChain", "Agentic AI and automation", "14634F"),
    "langgraph": ("LangGraph", "Agentic AI and automation", "4D468D"),
    "crewai": ("CrewAI", "Agentic AI and automation", "8B3C61"),
    "autogen-agentchat": ("AutoGen", "Agentic AI and automation", None),
    "pandas": ("pandas", "Data and analytics", "51478A"),
    "numpy": ("NumPy", "Data and analytics", "295E86"),
    "polars": ("Polars", "Data and analytics", None),
    "matplotlib": ("Matplotlib", "Data and analytics", None),
    "streamlit": ("Streamlit", "Data and analytics", "A92846"),
    "psycopg": ("PostgreSQL", "Databases", "315C82"),
    "psycopg2": ("PostgreSQL", "Databases", "315C82"),
    "pg": ("PostgreSQL", "Databases", "315C82"),
    "pymongo": ("MongoDB", "Databases", "22674C"),
    "mongodb": ("MongoDB", "Databases", "22674C"),
    "redis": ("Redis", "Databases", "993D48"),
    "sqlite3": ("SQLite", "Databases", "326083"),
    "@supabase/supabase-js": ("Supabase", "Databases", "186849"),
    "supabase": ("Supabase", "Databases", "186849"),
    "firebase-auth": ("Firebase Authentication", "Cloud and deployment", None),
    "firebase-firestore": ("Firestore", "Databases", None),
    "firebase/auth": ("Firebase Authentication", "Cloud and deployment", None),
    "firebase/firestore": ("Firestore", "Databases", None),
    "firebase": ("Firebase SDK", "Cloud and deployment", "825419"),
    "boto3": ("AWS SDK", "Cloud and deployment", None),
    "@aws-sdk/client-s3": ("AWS SDK", "Cloud and deployment", None),
    "android": ("Android", "Mobile", "24704A"),
    "androidx.compose": ("Jetpack Compose", "Mobile", "28657E"),
    "androidx.compose.material3": ("Material 3", "Mobile", None),
    "androidx.room": ("Room", "Mobile", None),
    "androidx.datastore": ("DataStore", "Mobile", None),
    "androidx.work": ("WorkManager", "Mobile", None),
    "kotlinx.coroutines": ("Coroutines", "Mobile", None),
    "retrofit2": ("Retrofit", "Mobile", None),
    "react-native": ("React Native", "Mobile", "12617A"),
    "flutter": ("Flutter", "Mobile", "176891"),
    "docker": ("Docker", "Cloud and DevOps", "1B5C92"),
    "compose-file": ("Docker Compose", "Cloud and DevOps", None),
    "kubernetes": ("Kubernetes", "Cloud and DevOps", "3152A5"),
    "terraform": ("Terraform", "Cloud and DevOps", "5A419A"),
    "github-actions": ("GitHub Actions", "Cloud and DevOps", "31548F"),
    "netlify": ("Netlify", "Cloud and deployment", "156A70"),
    "vercel": ("Vercel", "Cloud and deployment", "202536"),
    "pytest": ("pytest", "Testing", "235A80"),
    "vitest": ("Vitest", "Testing", "426925"),
    "jest": ("Jest", "Testing", "89374A"),
    "@playwright/test": ("Playwright", "Testing", "276346"),
    "arduino": ("Arduino", "IoT and embedded systems", "176D75"),
    "mfrc522": ("RFID", "IoT and embedded systems", None),
    "hx711": ("HX711", "IoT and embedded systems", None),
    "platformio": ("PlatformIO", "IoT and embedded systems", None),
}
LANGUAGE_COLORS = {
    "Python": "305F85", "TypeScript": "24578A", "Kotlin": "6341A9", "JavaScript": "745C16",
    "C": "465A83", "Java": "A04A26", "Go": "196882", "Rust": "825035", "PowerShell": "304F99",
}
TECH_DETAILS = {name: (category, color) for name, category, color in TECHNOLOGIES.values()}
IGNORED = {
    "node_modules", "vendor", "vendors", "vendored", "third_party", "third-party", "external",
    "generated", "dist", "build", "target", "out", "coverage", "examples", "example",
    "samples", "sample", "docs", "fixtures", "testdata", "__pycache__", ".venv", "venv",
    ".gradle", ".next", ".terraform", ".git", "migrations", "scaffold", "starter",
}
SOURCE_EXTENSIONS = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".java", ".kt", ".dart", ".ino", ".cpp", ".h"}
MANIFESTS = {
    "pyproject.toml", "package.json", "pom.xml", "build.gradle", "build.gradle.kts",
    "settings.gradle", "settings.gradle.kts", "libs.versions.toml", "cargo.toml", "go.mod",
    "androidmanifest.xml", "docker-compose.yml", "docker-compose.yaml", "compose.yml",
    "compose.yaml", "netlify.toml", "vercel.json", "firebase.json", "pubspec.yaml",
    "platformio.ini", "supabase/config.toml",
}
MAX_MANIFESTS = 32
MAX_SOURCE_FILES = 18
MAX_BLOB_BYTES = 96_000

CATEGORIES = {
    "Agentic AI and automation": {"agentic-ai", "ai-agents", "automation", "multi-agent", "langchain", "langgraph", "crewai"},
    "AI and machine learning": {"ai", "machine-learning", "deep-learning", "computer-vision", "tensorflow", "pytorch", "opencv"},
    "Data science and analytics": {"data-science", "data-analysis", "data-analytics", "pandas", "numpy"},
    "Android and mobile development": {"android", "jetpack-compose", "mobile", "react-native", "flutter"},
    "Front-end development": {"frontend", "front-end", "react", "vue-js", "angular", "svelte", "vite", "tailwind-css"},
    "Backend development": {"backend", "back-end", "fastapi", "flask", "django", "express", "spring-boot", "rest-api", "gin", "axum"},
    "Cloud and DevOps": {"devops", "cloud", "docker", "docker-compose", "kubernetes", "terraform", "github-actions"},
    "IoT and embedded systems": {"iot", "embedded", "arduino", "platformio", "esp32", "rfid"},
    "Cybersecurity": {"cybersecurity", "security", "cryptography"},
    "Academic and hackathon projects": {"academic", "hackathon", "smart-india-hackathon"},
}


def path_kind(path):
    file = PurePosixPath(path.lower())
    if not re.fullmatch(r"[A-Za-z0-9_./\- ]+", path) or ".." in file.parts:
        return None
    if set(file.parts) & IGNORED or file.parts[:2] == (".github", "issue_template") or re.search(r"\.(?:min|generated|bundle|lock)\.", file.name):
        return None
    if (
        file.name in MANIFESTS
        or file.name.startswith(("requirements", "dockerfile"))
        and (file.suffix == ".txt" or file.name.startswith("dockerfile"))
        or file.suffix in {".tf", ".yml", ".yaml"}
        or file.as_posix().endswith("supabase/config.toml")
    ):
        return "manifest"
    if file.suffix in SOURCE_EXTENSIONS and not file.name.endswith(".d.ts"):
        return "source"
    return None


def meaningful_file(path):
    file = PurePosixPath(path.lower())
    if file.suffix in {".yml", ".yaml"}:
        return path_kind(path) is not None and (
            file.name in MANIFESTS or file.parts[:2] == (".github", "workflows")
            or bool(set(file.parts[:-1]) & {"k8s", "kubernetes", "helm", "deploy", "manifests"})
        )
    return (
        path_kind(path) is not None
        or not (set(file.parts) & IGNORED) and re.fullmatch(r"[A-Za-z0-9_./\- ]+", path) is not None
        and not re.search(r"\.(?:min|generated|bundle|lock)\.", file.name)
        and file.suffix in {".c", ".cc", ".cxx", ".cs", ".css", ".go", ".htm", ".html", ".ipynb",
                            ".php", ".ps1", ".rb", ".rs", ".sh", ".sql", ".swift"}
    )


def dependency_keys(path, content):
    file = PurePosixPath(path.lower())
    name = file.name
    requirements = []
    try:
        if name == "package.json":
            manifest = json.loads(content)
            for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                table = manifest.get(key)
                if isinstance(table, dict):
                    requirements.extend(requirement for requirement in table if isinstance(requirement, str))
        elif name == "pyproject.toml":
            manifest = tomllib.loads(content)
            project = manifest.get("project", {})
            requirements.extend(project.get("dependencies", []))
            for group in project.get("optional-dependencies", {}).values():
                requirements.extend(group)
            requirements.extend(manifest.get("tool", {}).get("poetry", {}).get("dependencies", {}))
            for group in manifest.get("tool", {}).get("poetry", {}).get("group", {}).values():
                requirements.extend(group.get("dependencies", {}))
        elif name == "cargo.toml":
            manifest = tomllib.loads(content)
            for section in ("dependencies", "dev-dependencies", "build-dependencies"):
                for package, value in manifest.get(section, {}).items():
                    requirements.append(value.get("package", package) if isinstance(value, dict) else package)
        elif name.startswith("requirements") and file.suffix == ".txt":
            requirements.extend(content.splitlines())
        elif name == "pom.xml":
            root = ElementTree.fromstring(content)
            for parent in root.findall(".//{*}dependencies") + root.findall("./{*}parent"):
                if parent.tag.endswith("parent"):
                    requirements.append(parent.findtext("./{*}artifactId", default=""))
                else:
                    requirements.extend(node.findtext("./{*}artifactId", default="") for node in parent)
        elif name == "go.mod":
            return set(re.findall(r"(?m)^\s*(?:require\s+)?github\.com/([\w-]+/[\w-]+)\s+v\S+\s*$", content))
        elif name == "pubspec.yaml":
            if re.search(r"(?m)^\s+flutter:\s*(?:\n\s+sdk:\s*flutter)?", content):
                return {"flutter"}
    except (ValueError, TypeError, AttributeError, ElementTree.ParseError):
        # Partially written or nonstandard manifests supply no dependency evidence.
        return set()
    return {
        match[0].lower().replace("_", "-")
        for requirement in requirements if isinstance(requirement, str)
        if (match := re.match(r"^\s*([@A-Za-z0-9][A-Za-z0-9_./@-]*)", requirement))
    }


def source_keys(path, content):
    suffix = PurePosixPath(path).suffix.lower()
    if suffix == ".py":
        try:
            nodes = ast.walk(ast.parse(content))
            return {
                name.replace("_", "-")
                for node in nodes
                for name in (
                    [item.name.split(".")[0] for item in node.names] if isinstance(node, ast.Import)
                    else [node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.module and not node.level
                    else []
                )
            }
        except (SyntaxError, ValueError, RecursionError):
            return set()
    if suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs"}:
        return set(re.findall(
            r"""(?m)^[ \t]*(?:import(?:[ \t]+[^;\n]*?[ \t]+from)?[ \t]*|(?:const|let|var)[ \t]+[^=\n]+=[ \t]*require\([ \t]*)['"]([^./'"][^'"]*)['"]""",
            content,
        ))
    if suffix in {".ino", ".h", ".cpp"}:
        return {key.lower() for key in re.findall(r"(?mi)^\s*#\s*include\s+[<\"](Arduino|MFRC522|HX711)\.h[>\"]", content)}
    imports = set(re.findall(r"(?m)^[ \t]*import[ \t]+([\w.]+)", content))
    return {key for key in TECHNOLOGIES if any(item == key or item.startswith(key + ".") for item in imports)}


def configuration_keys(path, content):
    file = PurePosixPath(path.lower())
    name = file.name
    if name.startswith("dockerfile") and re.search(r"(?im)^\s*FROM\s+\S+", content):
        return {"docker"}
    if name.startswith(("docker-compose.", "compose.")) and re.search(r"(?m)^services:\s*(?:$|[{\w])", content):
        return {"docker", "compose-file"}
    if file.suffix == ".tf" and re.search(r'(?m)^\s*(?:terraform|resource|provider|module)\b', content):
        return {"terraform"}
    if file.parts[:2] == (".github", "workflows") and re.search(r"(?m)^jobs:\s*$", content):
        return {"github-actions"}
    if file.suffix in {".yml", ".yaml"} and re.search(r"(?m)^apiVersion:\s*\S+", content) and re.search(r"(?m)^kind:\s*\S+", content):
        return {"kubernetes"}
    if name in {"netlify.toml", "vercel.json", "platformio.ini"} and content.strip():
        return {{"netlify.toml": "netlify", "vercel.json": "vercel", "platformio.ini": "platformio"}[name]}
    if file.as_posix().endswith("supabase/config.toml"):
        return {"supabase"}
    if name == "androidmanifest.xml" and "<manifest" in content:
        return {"android"}
    if name in {"build.gradle", "build.gradle.kts", "libs.versions.toml"}:
        coordinates = {
            "com.android.application": "android", "com.android.library": "android",
            "androidx.compose": "androidx.compose", "androidx.compose.material3": "androidx.compose.material3",
            "androidx.room": "androidx.room", "androidx.datastore": "androidx.datastore",
            "androidx.work": "androidx.work", "org.jetbrains.kotlinx:kotlinx-coroutines": "kotlinx.coroutines",
            "com.squareup.retrofit2": "retrofit2", ":firebase-auth": "firebase-auth",
            ":firebase-firestore": "firebase-firestore",
        }
        literals = re.findall(r"""['"]([\w.:-]+)['"]""", content)
        return {
            key for coordinate, key in coordinates.items()
            if any(
                value == coordinate or value.startswith(coordinate + ":")
                or coordinate.startswith(":") and coordinate in value
                or coordinate.endswith("coroutines") and value.startswith(coordinate + "-")
                for value in literals
            )
        }
    return set()


def scan(client, owner, repo, tree):
    evidence = defaultdict(set)
    files = [
        item for item in tree
        if item["type"] == "blob" and item.get("mode") in {"100644", "100755"}
    ]
    for item in files:
        path = item["path"]
        if path_kind(path) == "source" and path.lower().endswith(".ino"):
            evidence["Arduino"].add(("source extension", path))
    candidates = sorted(
        (item for item in files if 0 < item.get("size", 0) <= MAX_BLOB_BYTES),
        key=lambda item: (item["path"].count("/"), item["path"]),
    )
    generated_paths = set()
    for kind, limit in (("manifest", MAX_MANIFESTS), ("source", MAX_SOURCE_FILES)):
        selected = [item for item in candidates if path_kind(item["path"]) == kind]
        for item in selected[:limit]:
            path = item["path"]
            content = client.blob(owner, repo, item["sha"])
            if re.search(r"(?i)auto[- ]generated|generated by|do not edit", "\n".join(content.splitlines()[:8])):
                generated_paths.add(path)
                continue
            kinds = (
                (("direct dependency", dependency_keys(path, content)), ("configuration", configuration_keys(path, content)))
                if kind == "manifest" else (("source import", source_keys(path, content)),)
            )
            for evidence_kind, keys in kinds:
                for key in keys:
                    if key in TECHNOLOGIES:
                        name, _, _ = TECHNOLOGIES[key]
                        evidence[name].add((evidence_kind, path))
    language_signals = {
        "python": {".py"}, "kotlin": {".kt", ".kts"}, "java": {".java"}, "javascript": {".js", ".jsx", ".mjs"},
        "typescript": {".ts", ".tsx"}, "powershell": {".ps1"}, "c": {".c"}, "c++": {".cpp", ".cc", ".cxx", ".ino"},
        "c#": {".cs"}, "go": {".go"}, "rust": {".rs"}, "html": {".html", ".htm"}, "css": {".css"},
        "dart": {".dart"}, "ruby": {".rb"}, "shell": {".sh"}, "swift": {".swift"}, "php": {".php"},
    }
    for language in repo["languages"]:
        name = language["node"]["name"]
        suffixes = language_signals.get(name.casefold())
        if suffixes:
            matching = sorted(item["path"] for item in files if item["path"] not in generated_paths and
                              meaningful_file(item["path"]) and PurePosixPath(item["path"].lower()).suffix in suffixes)
            if matching:
                evidence[name].add(("GitHub language and tracked file", matching[0]))
        elif name not in {"Dockerfile", "YAML", "JSON", "Markdown", "Jupyter Notebook"}:
            evidence[name].add(("GitHub language", ""))
    return {
        name: [{"kind": kind, "path": path} for kind, path in sorted(found)]
        for name, found in sorted(evidence.items(), key=lambda pair: pair[0].casefold())
    }


def infer_categories(repo):
    signals = {item.casefold().replace(" ", "-").replace(".", "-") for item in repo["technologies"]}
    signals.update(topic.casefold() for topic in repo["topics"])
    categories = [category for category, identifiers in CATEGORIES.items() if signals & identifiers]
    if "Front-end development" in categories and "Backend development" in categories:
        categories.insert(0, "Full-stack development")
    return categories or ["Programming and problem solving"]
