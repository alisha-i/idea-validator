"""Small raw records in the exact shape each official API returns (fields trimmed). Test-only data."""

HN_SHOW = {
    "source": "hackernews",
    "kind": "story",
    "external_id": "41000001",
    "payload": {
        "objectID": "41000001",
        "title": "Show HN: Syllabix – turn any course outline into a weekly study plan",
        "url": "https://github.com/acme/syllabix?utm_source=hn",
        "points": 212,
        "num_comments": 87,
        "created_at_i": 1714000000,
        "story_text": None,
    },
}

HN_ASK = {
    "source": "hackernews",
    "kind": "story",
    "external_id": "41000002",
    "payload": {
        "objectID": "41000002",
        "title": "Ask HN: How do you plan revision for six university courses at once?",
        "url": None,
        "points": 45,
        "num_comments": 60,
        "created_at_i": 1716000000,
        "story_text": "Planning revision by hand is tedious and I keep missing exams. Existing planners need manual setup.",
    },
}

GH_REPO = {
    "source": "github",
    "kind": "repo",
    "external_id": "9001",
    "payload": {
        "id": 9001,
        "name": "syllabix",
        "full_name": "acme/syllabix",
        "html_url": "https://github.com/acme/syllabix",
        "description": "Turns university course outlines (PDF) into a weekly revision schedule with reminders",
        "topics": ["education", "study", "planner"],
        "stargazers_count": 1200,
        "forks_count": 40,
        "open_issues_count": 12,
        "created_at": "2024-03-01T10:00:00Z",
        "pushed_at": "2026-10-01T10:00:00Z",
    },
}

GH_ISSUE = {
    "source": "github",
    "kind": "issue",
    "external_id": "77001",
    "payload": {
        "id": 77001,
        "title": "Importing PDF outlines with tables is broken and slow",
        "body": "When the outline has a table of dates the parser misses them. ```trace``` Very annoying for exam season.",
        "html_url": "https://github.com/acme/syllabix/issues/31",
        "repository_url": "https://api.github.com/repos/acme/syllabix",
        "comments": 9,
        "reactions": {"total_count": 14},
        "labels": [{"name": "bug"}],
        "created_at": "2026-09-10T08:00:00Z",
    },
}

GH_REPO2 = {
    "source": "github",
    "kind": "repo",
    "external_id": "9002",
    "payload": {
        "id": 9002,
        "name": "standup-bot",
        "full_name": "devco/standup-bot",
        "html_url": "https://github.com/devco/standup-bot",
        "description": "Writes daily standup notes automatically from your git commits and pull requests",
        "topics": ["developer-tools", "git", "productivity"],
        "stargazers_count": 300,
        "created_at": "2025-01-05T10:00:00Z",
    },
}

REDDIT = {
    "source": "reddit",
    "kind": "post",
    "external_id": "abc12",
    "payload": {
        "data": {
            "id": "abc12",
            "title": "I built a budgeting app for students who share rent with roommates",
            "selftext": "Splitting bills manually was annoying, so I made an expense tracker for shared flats.",
            "permalink": "/r/SideProject/comments/abc12/i_built_a_budgeting_app/",
            "url": "https://splitflat.app",
            "subreddit": "SideProject",
            "score": 150,
            "num_comments": 40,
            "created_utc": 1725000000,
        }
    },
}

PH = {
    "source": "producthunt",
    "kind": "launch",
    "external_id": "ph1",
    "payload": {
        "id": "ph1",
        "name": "FocusRoom",
        "tagline": "Virtual co-working rooms for students who procrastinate",
        "description": "Study with others on camera, timed sessions.",
        "website": "https://focusroom.io",
        "url": "https://www.producthunt.com/posts/focusroom",
        "votesCount": 420,
        "createdAt": "2026-02-02T00:00:00Z",
        "topics": {"edges": [{"node": {"name": "Education"}}, {"node": {"name": "Productivity"}}]},
    },
}

THIN = {
    "source": "github",
    "kind": "repo",
    "external_id": "9999",
    "payload": {"id": 9999, "name": "x", "html_url": "https://github.com/a/x", "description": ""},
}

ALL = [HN_SHOW, HN_ASK, GH_REPO, GH_ISSUE, GH_REPO2, REDDIT, PH, THIN]
