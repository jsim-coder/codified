from __future__ import annotations

import json
import os
import threading

import pytest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from codified import __version__
from codified.enquiries import INTERESTS, SUCCESS_MESSAGE
from codified.articles import build_articles
from codified.projects import build_projects
from codified.security_headers import CONTENT_SECURITY_POLICY, SECURITY_HEADERS
from codified.static_site import make_server, site_root

REPO = Path(__file__).resolve().parents[2]
PAGE = REPO / "frontend" / "src" / "index.html"
TEMPLATE = REPO / "infrastructure" / "site.yaml"
POLICY = REPO / "infrastructure" / "github-deploy-policy.json"
WORKFLOW = REPO / ".github" / "workflows" / "deploy-site.yml"

BANNED_COPY = (
    "Engineered differently",
    "reinvent how they build",
    "accelerated time to market, meaningful productivity",
    "Nearform",
    "nearform.com",
)


def test_version_is_the_ideation_release() -> None:
    assert __version__ == "0.6.0"


def test_preview_landing_states_the_customer_paths() -> None:
    preview = (REPO / "frontend" / "previews" / "landing.html").read_text(encoding="utf-8")
    deploy = (REPO / "scripts" / "deploy-site.sh").read_text(encoding="utf-8")
    assert "Preview" in preview
    assert "Small business and website creators" in preview
    assert "You want to rehost the website you already have." in preview
    assert "We partner with you to host your design." in preview
    assert "We partner with you to build a working model." in preview
    assert "your engineers" in preview
    assert "Or you leave it with us." in preview
    assert "noindex" in preview
    for banned in BANNED_COPY:
        assert banned not in preview
    assert "previews" not in deploy


def test_preview_three_keeps_preview_one_and_replaces_the_hero() -> None:
    preview = (REPO / "frontend" / "previews" / "preview-3.html").read_text(encoding="utf-8")
    deploy = (REPO / "scripts" / "deploy-site.sh").read_text(encoding="utf-8")
    assert "Enterprise software, re&#8209;engineered at AI speed." in preview
    assert "even if you never change a single pixel on the front end." in preview
    assert "Calculate your cloud savings" in preview
    assert "Book a 20-min architecture review" in preview
    assert 'href="/css/styles.css"' in preview
    assert 'href="/previews/landing.css"' in preview
    assert "consultancy.css" not in preview
    assert "Small business and website creators" in preview
    assert "We partner with you to host your design." in preview
    assert "noindex" in preview
    for banned in BANNED_COPY:
        assert banned not in preview
    assert "previews" not in deploy


def test_preview_four_pins_the_light_palette_and_title() -> None:
    preview = (REPO / "frontend" / "previews" / "preview-4.html").read_text(encoding="utf-8")
    styles = (REPO / "frontend" / "src" / "css" / "styles.css").read_text(encoding="utf-8")
    deploy = (REPO / "scripts" / "deploy-site.sh").read_text(encoding="utf-8")
    assert "<title>AI's Light Bulb Moment!</title>" in preview
    assert "<h1>AI's Light Bulb Moment!</h1>" in preview
    assert "For you" not in preview
    assert "Remember when it made sense to change your light bulbs to LEDs?" in preview
    assert "your website's Light Bulb moment." in preview
    assert "upgrade / refactor" in preview
    assert 'class="daylight"' in preview
    assert "Host your website fast" in preview
    assert "We partner with you to host your design." in preview
    assert "Automate workflow to save precious time" in preview
    assert "We build the integration" in preview
    assert "Host the automation" in preview
    assert "Explore the Possible" in preview
    assert "Calculate your cloud savings" not in preview
    assert 'src="/logo.png"' in preview
    assert "It's time to use AI to transform your applications" in preview
    assert "We partner with you to build a working model." in preview
    assert "--paper: #f3efe4" in styles
    assert "--deep: #141610" in styles
    assert "noindex" in preview
    for banned in BANNED_COPY:
        assert banned not in preview
    assert "previews" not in deploy


def test_consultancy_preview_is_local_only() -> None:
    preview = (REPO / "frontend" / "previews" / "consultancy.html").read_text(encoding="utf-8")
    deploy = (REPO / "scripts" / "deploy-site.sh").read_text(encoding="utf-8")
    assert "AI has transformed software." in preview
    assert "New ideas" in preview
    assert "Legacy modernisation" in preview
    assert "AI workflow integration" in preview
    assert "Audit and blueprint" in preview
    assert "Secure deployment and handover" in preview
    assert "Headshot to be added" in preview
    assert "Chartered" not in preview
    assert "noindex" in preview
    assert "id=\"enquiry-form\"" in preview
    for interest in INTERESTS:
        assert f'value="{interest}"' in preview
    for banned in BANNED_COPY:
        assert banned not in preview
    assert "innerHTML" not in preview
    assert "previews" not in deploy


def test_landing_page_states_the_practice() -> None:
    html = PAGE.read_text(encoding="utf-8")
    assert "AI's Light Bulb Moment!" in html
    assert "Host your websites - fast!" in html
    assert "Time saving automation" in html
    assert "We partner with you to realise your design." in html
    assert "Adopt AI to transform your applications - fast!" in html
    assert "We consult with you to build an accelerated software development strategy" in html
    assert "Explore the Possible" in html
    header = html.split("<nav class=\"nav\"", 1)[1].split("</nav>", 1)[0]
    assert header.index(">Creators</a>") < header.index(">Small Business</a>")
    assert header.index(">Small Business</a>") < header.index(">Enterprise</a>")
    assert header.index(">Enterprise</a>") < header.index(">Projects</a>")
    assert header.index(">Projects</a>") < header.index(">Articles</a>")
    assert "Share your vision" in html
    assert "Codified - Strategy, Technology and Security – Australia" in html
    assert ">Projects</a>" in html
    assert 'href="/admin.html">Admin</a>' in html
    assert "quiet site stays inexpensive" not in html
    assert "Calculate your cloud savings" not in html
    assert 'src="/logo.png"' in html
    assert "For you" not in html
    assert "noindex" not in html
    assert "id=\"enquiry-form\"" in html
    assert "action=\"/api/enquiries\"" in html
    assert "<script src=\"/js/enquiry.js\"></script>" in html
    assert "company_website" in html
    for interest in INTERESTS:
        assert f'value="{interest}"' in html
    for banned in BANNED_COPY:
        assert banned not in html
    assert "innerHTML" not in html
    assert "@" not in html.split("enquiry-form", 1)[1].split("</form>", 1)[0]


def test_forthcoming_pages_do_not_invent_work() -> None:
    articles = (site_root() / "articles.html").read_text(encoding="utf-8")
    assert "Case study" not in articles
    for banned in BANNED_COPY:
        assert banned not in articles


def test_article_body_renders_bold_and_lists(tmp_path: Path) -> None:
    source = tmp_path / "notes"
    source.mkdir()
    (source / "2026-11-22-marked.md").write_text(
        "# Marked note\n\n"
        "Standfirst with **stars** left as typed.\n\n"
        "A **bold** claim and a <tag>.\n\n"
        "* First **item**\n"
        "* Second <item>\n\n"
        "1. One\n"
        "2. Two\n\n"
        "## A heading\n\n"
        "Use a | b in prose.\n\n"
        "| Tool | Cost |\n"
        "| --- | ---: |\n"
        "| **Lambda** | a few dollars |\n"
        "| <script> | 0 |\n\n"
        "<script>alert(1)</script>\n",
        encoding="utf-8",
    )
    site = tmp_path / "site"
    build_articles(source, site)
    page = (site / "articles" / "marked.html").read_text(encoding="utf-8")
    index = (site / "articles.html").read_text(encoding="utf-8")
    assert "Standfirst with **stars** left as typed." in page
    assert "<strong>" not in index
    assert "<p>A <strong>bold</strong> claim and a &lt;tag&gt;.</p>" in page
    assert "<ul>\n        <li>First <strong>item</strong></li>\n        <li>Second &lt;item&gt;</li>\n      </ul>" in page
    assert "<ol>\n        <li>One</li>\n        <li>Two</li>\n      </ol>" in page
    assert "<h2>A heading</h2>" in page
    assert "<p>Use a | b in prose.</p>" in page
    assert "<th>Tool</th>" in page
    assert '<th class="right">Cost</th>' in page
    assert "<td><strong>Lambda</strong></td>" in page
    assert '<td class="right">a few dollars</td>' in page
    assert "<td>&lt;script&gt;</td>" in page
    assert "<script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_articles_page_reads_the_store() -> None:
    page = (site_root() / "articles.html").read_text(encoding="utf-8")
    script = (site_root() / "js" / "articles.js").read_text(encoding="utf-8")
    assert 'src="/js/articles.js"' in page
    assert "textContent" in script
    for banned in ("innerHTML", "eval(", "document.write", "new Function"):
        assert banned not in script
    deploy = (REPO / "scripts" / "deploy-site.sh").read_text(encoding="utf-8")
    assert '--exclude "media/*"' in deploy
    assert "seed-posts.py" in deploy


def test_article_notes_are_dated_and_keep_one_image(tmp_path: Path) -> None:
    source = tmp_path / "notes"
    source.mkdir()
    (source / "2026-11-20-older-note.md").write_text(
        "# Older note\n\nThe earlier standfirst.\n\nA following paragraph.\n",
        encoding="utf-8",
    )
    (source / "2026-11-22-newer-note.md").write_text(
        "# Newer <note>\n\nA later standfirst & more.\n",
        encoding="utf-8",
    )
    figure = source / "newer-note"
    figure.mkdir()
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
    )
    (figure / "desk.png").write_bytes(png)
    (figure / "notes.txt").write_text("skip", encoding="utf-8")
    site = tmp_path / "site"
    build_articles(source, site)
    index = (site / "articles.html").read_text(encoding="utf-8")
    assert index.index("desk.png") < index.index("Newer")
    assert index.index("Newer") < index.index("Older note")
    assert "22 November 2026" in index
    assert 'src="/articles/newer-note/desk.png"' in index
    page = (site / "articles" / "newer-note.html").read_text(encoding="utf-8")
    assert "<h1>Newer &lt;note&gt;</h1>" in page
    assert page.index('class="article-figure"') < page.index('class="standfirst"')
    assert "A later standfirst &amp; more." in page
    assert 'class="article-figure" src="/articles/newer-note/desk.png"' in page
    assert (site / "articles" / "newer-note" / "desk.png").read_bytes() == png
    assert not (site / "articles" / "newer-note" / "notes.txt").exists()
    (figure / "second.png").write_bytes(png)
    with pytest.raises(ValueError):
        build_articles(source, site)


def test_project_pages_read_the_store() -> None:
    live_index = (site_root() / "projects.html").read_text(encoding="utf-8")
    script = (site_root() / "js" / "projects.js").read_text(encoding="utf-8")
    assert "Here are some of the projects delivered by Codified." in live_index
    assert "Each card provides a short brief of the project." in live_index
    assert "/js/projects.js" in live_index
    assert "article-row has-figure" in script
    assert "project-shot" in script
    assert "snap-grid" not in script
    assert "textContent" in script
    for banned in ("innerHTML", "eval(", "document.write", "new Function"):
        assert banned not in script
    assert not (site_root() / "projects" / "mitigate.html").exists()
    assert not (site_root() / "work.html").exists()
    assert 'href="/projects.html">Projects</a>' in PAGE.read_text(encoding="utf-8")
    deploy = (REPO / "scripts" / "deploy-site.sh").read_text(encoding="utf-8")
    assert "seed-projects.py" in deploy
    assert "build-projects.py" not in deploy
    assert "project_posts.py" in deploy


def test_project_body_renders_bold_and_lists(tmp_path: Path) -> None:
    source = tmp_path / "briefs"
    source.mkdir()
    (source / "01-sample.md").write_text(
        "# Sample\n\n"
        "Card with **stars** left as typed.\n\n"
        "A **bold** claim and a <tag>.\n\n"
        "* First **item**\n"
        "* Second <item>\n\n"
        "1. One\n"
        "2. Two\n\n"
        "## A heading\n\n"
        "| Tool | Cost |\n"
        "| --- | ---: |\n"
        "| **Lambda** | a few dollars |\n"
        "| <script> | 0 |\n\n"
        "<script>alert(1)</script>\n",
        encoding="utf-8",
    )
    site = tmp_path / "site"
    build_projects(source, site)
    page = (site / "projects" / "sample.html").read_text(encoding="utf-8")
    index = (site / "projects.html").read_text(encoding="utf-8")
    assert "Card with **stars** left as typed." in page
    assert "Card with **stars** left as typed." in index
    assert "<strong>" not in index
    assert "<p>A <strong>bold</strong> claim and a &lt;tag&gt;.</p>" in page
    assert "<ul>\n        <li>First <strong>item</strong></li>\n        <li>Second &lt;item&gt;</li>\n      </ul>" in page
    assert "<ol>\n        <li>One</li>\n        <li>Two</li>\n      </ol>" in page
    assert "<h2>A heading</h2>" in page
    assert "<th>Tool</th>" in page
    assert '<th class="right">Cost</th>' in page
    assert "<td><strong>Lambda</strong></td>" in page
    assert "<td>&lt;script&gt;</td>" in page
    assert "<script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_project_brief_escapes_markup(tmp_path: Path) -> None:
    source = tmp_path / "briefs"
    source.mkdir()
    (source / "01-sample.md").write_text("# <Alert>\n\nA <card>.\n\nMore & detail.\n", encoding="utf-8")
    site = tmp_path / "site"
    build_projects(source, site)
    page = (site / "projects" / "sample.html").read_text(encoding="utf-8")
    assert "<Alert>" not in page
    assert "&lt;Alert&gt;" in page
    assert "&lt;card&gt;" in page
    assert "More &amp; detail." in page


def test_project_snaps_are_copied_from_the_brief_folder(tmp_path: Path) -> None:
    source = tmp_path / "briefs"
    shots = source / "sample"
    shots.mkdir(parents=True)
    (source / "01-sample.md").write_text("# Sample\n\nA short card.\n", encoding="utf-8")
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000a49444154789c63000100000500010d0a2db40000000049454e44ae426082"
    )
    (shots / "01-home.png").write_bytes(png)
    (shots / "notes.txt").write_text("skip", encoding="utf-8")
    site = tmp_path / "site"
    build_projects(source, site)
    page = (site / "projects" / "sample.html").read_text(encoding="utf-8")
    assert 'src="/projects/sample/01-home.png"' in page
    assert 'alt="home"' in page
    assert (site / "projects" / "sample" / "01-home.png").read_bytes() == png
    assert not (site / "projects" / "sample" / "notes.txt").exists()
    (shots / "01-home.png").unlink()
    build_projects(source, site)
    again = (site / "projects" / "sample.html").read_text(encoding="utf-8")
    assert 'class="snap" src=' not in again
    assert not (site / "projects" / "sample").exists()


def test_admin_page_is_private_and_does_not_inject_html() -> None:
    page = (site_root() / "admin.html").read_text(encoding="utf-8")
    articles = (site_root() / "admin-articles.html").read_text(encoding="utf-8")
    briefs = (site_root() / "admin-briefs.html").read_text(encoding="utf-8")
    projects = (site_root() / "admin-projects.html").read_text(encoding="utf-8")
    script = (site_root() / "js" / "admin.js").read_text(encoding="utf-8")
    config = (site_root() / "js" / "admin-config.js").read_text(encoding="utf-8")
    assert "noindex" in page
    assert "noindex" in articles
    assert "noindex" in briefs
    assert "noindex" in projects
    assert "<h1>Admin</h1>" in page
    assert "post-form" not in page
    assert "enquiry-rows" not in page
    assert 'href="/admin-briefs.html">Briefs</a>' in page
    assert 'href="/admin-articles.html">Articles</a>' in page
    assert 'href="/admin-projects.html">Projects</a>' in page
    assert "Add pictures" in articles
    assert "That picture could not be reduced under 5 MB." in script
    assert "Use a picture under 2 MB." not in script
    assert ">Cancel</button>" in articles
    assert ">Hide</button>" in articles
    assert "Remove" not in articles
    assert "enquiry-rows" in briefs
    assert "project-form" in projects
    assert "Add pictures" in projects
    assert ">Cancel</button>" in projects
    assert ">Hide</button>" in projects
    assert "Remove" not in projects
    assert "Names and email addresses" not in page
    assert "gmail" not in page
    assert "gmail" not in articles
    assert "mailto:" not in page
    assert "mailto:" not in articles
    assert "window.CODIFIED_ADMIN = null;" in config
    assert "textContent" in script
    assert "admin-article-row" in script
    for banned in ("innerHTML", "eval(", "document.write", "new Function"):
        assert banned not in script


def test_page_script_does_not_inject_html() -> None:
    script = (site_root() / "js" / "enquiry.js").read_text(encoding="utf-8")
    assert "textContent" in script
    for banned in ("innerHTML", "eval(", "document.write", "new Function"):
        assert banned not in script


def test_template_is_private_https_and_low_cost() -> None:
    template = TEMPLATE.read_text(encoding="utf-8")
    certificate = (REPO / "infrastructure" / "certificate.yaml").read_text(encoding="utf-8")
    deploy = (REPO / "scripts" / "deploy-site.sh").read_text(encoding="utf-8")
    assert "Deploy this stack in ap-southeast-2" in template
    assert "AWS::S3::Bucket" in template
    assert "AWS::CertificateManager::Certificate" not in template
    assert "Deploy this stack in us-east-1" in certificate
    assert "AWS::CertificateManager::Certificate" in certificate
    assert "codified.com.au" in certificate
    assert CONTENT_SECURITY_POLICY in template
    for flag in (
        "BlockPublicAcls: true",
        "IgnorePublicAcls: true",
        "BlockPublicPolicy: true",
        "RestrictPublicBuckets: true",
    ):
        assert flag in template
    assert "OriginAccessControl" in template
    assert "TLSv1.2_2021" in template
    assert "redirect-to-https" in template
    assert "PriceClass_200" in template
    assert "Principal: \"*\"" not in template
    assert "PublicRead" not in template
    assert "AWS::WAFv2" not in template
    assert "AWS::ApiGateway::" not in template
    assert "AWS::DynamoDB::Table" in template
    assert "AWS::Lambda::Function" in template
    assert "AWS::ApiGatewayV2::Api" in template
    assert "PAY_PER_REQUEST" in template
    assert "dynamodb:PutItem" in template
    assert "dynamodb:Query" in template
    assert "dynamodb:GetItem" in template
    assert "dynamodb:UpdateItem" in template
    assert "dynamodb:Scan" not in template
    assert "ses:SendEmail" in template
    assert "ses:FromAddress" not in template
    assert "PointInTimeRecoveryEnabled: true" in template
    assert "VersioningConfiguration" in template
    assert "ContentApiCachePolicy" in template
    assert "DefaultTTL: 60" in template
    assert "POST /api/uploads" in template
    assert "s3:GetObject" in template
    assert "AWS::Cognito::UserPool" in template
    assert "GenerateSecret: false" in template
    assert 'MfaConfiguration: "ON"' in template
    assert "GET /api/enquiries" in template
    assert "POST /api/enquiries/update" in template
    assert "James.Renouf@gmail.com" in template
    assert "waterrelief" not in template
    assert "POST /api/enquiries" in template
    assert "ThrottlingRateLimit: 2" in template
    assert "ThrottlingBurstLimit: 5" in template
    assert "Default: codified" in template
    assert "${NamePrefix}-enquiries" in template
    assert "${NamePrefix}-articles" in template
    assert "GET /api/posts" in template
    assert "GET /api/projects" in template
    assert "media/posts/*" in template
    assert "media/projects/*" in template
    assert "codified-articles" in POLICY.read_text(encoding="utf-8")
    assert "DenyCloudFrontLambdaPackages" in template
    assert "DeletionPolicy: Retain" in template
    assert 'NAME_PREFIX="${CODIFIED_NAME_PREFIX:-codified}"' in deploy
    assert 'ARTIFACT_BUCKET="${NAME_PREFIX}-artifacts-${ACCOUNT}"' in deploy
    assert "previews" not in deploy
    assert "acknowledgement.txt" in deploy
    assert "CODIFIED_ENVIRONMENT" in deploy
    assert "CODIFIED_NAME_PREFIX" in deploy
    assert "CODIFIED_STACK" in deploy
    assert ".venv/Scripts/python.exe" in deploy
    assert 'import sys' in deploy


def test_github_deploy_has_no_long_lived_keys() -> None:
    workflow = WORKFLOW.read_text(encoding="utf-8")
    policy = POLICY.read_text(encoding="utf-8")
    assert "id-token: write" in workflow
    assert "workflow_dispatch:" in workflow
    assert "role-to-assume:" in workflow
    assert "AWS_ACCESS_KEY_ID" not in workflow
    assert "AWS_SECRET_ACCESS_KEY" not in workflow
    assert "__ACCOUNT_ID__" in policy
    assert "__HOSTED_ZONE_ID__" in policy
    assert "ap-southeast-2:__ACCOUNT_ID__:stack/codified-site" in policy
    assert "us-east-1:__ACCOUNT_ID__:stack/codified-certificate" in policy
    assert "arn:aws:iam::__ACCOUNT_ID__:role/codified-enquiry" in policy
    assert "lambda:CreateFunction" in policy
    assert "lambda:DeleteFunction" not in policy
    assert "dynamodb:CreateTable" in policy
    assert "dynamodb:DeleteTable" not in policy
    assert "s3:DeleteBucket" not in policy
    assert "iam:DeleteRole\"" not in policy.replace("iam:DeleteRolePolicy", "")
    assert "needs: test" in workflow
    assert "actions/checkout@11d5960a326750d5838078e36cf38b85af677262" in workflow
    assert "iam:PassRole" in policy
    assert "lambda.amazonaws.com" in policy
    assert "cognito-idp:CreateUserPool" in policy
    assert "ses:CreateEmailIdentity" in policy
    assert "ses:SendEmail" not in policy
    for forbidden in ("s3:*", "iam:*", "lambda:*", "dynamodb:*"):
        assert forbidden not in policy
    enquiry_policy = policy.split('"Sid": "EnquiryTable"')[1].split('"Sid": "ArticleTableData"')[0]
    article_policy = policy.split('"Sid": "ArticleTableData"')[1].split('"Sid": "EnquiryLogs"')[0]
    assert "dynamodb:PutItem" not in enquiry_policy
    assert "dynamodb:PutItem" in article_policy
    assert "table/codified-enquiries" not in article_policy


def test_local_server_sends_security_headers_and_saves_an_enquiry(tmp_path: Path) -> None:
    store = tmp_path / "enquiries.jsonl"
    os.environ["CODIFIED_ENQUIRY_FILE"] = str(store)
    server = make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        with urlopen(f"http://127.0.0.1:{port}/previews/landing.html", timeout=5) as response:
            preview = response.read().decode("utf-8")
            assert response.status == 200
            assert "What you need. Then what we do." in preview

        with urlopen(f"http://127.0.0.1:{port}/previews/consultancy.html", timeout=5) as response:
            consultancy = response.read().decode("utf-8")
            assert response.status == 200
            assert "Schedule a discovery call" in consultancy

        with urlopen(f"http://127.0.0.1:{port}/previews/preview-3.html", timeout=5) as response:
            third = response.read().decode("utf-8")
            assert response.status == 200
            assert "re&#8209;engineered at AI speed." in third
            assert response.headers["X-Content-Type-Options"] == "nosniff"

        with urlopen(f"http://127.0.0.1:{port}/previews/preview-4.html", timeout=5) as response:
            fourth = response.read().decode("utf-8")
            assert response.status == 200
            assert "AI's Light Bulb Moment!" in fourth

        hidden = Request(f"http://127.0.0.1:{port}/previews/../src/index.html", method="GET")
        try:
            urlopen(hidden, timeout=5)
            raise AssertionError("preview path escaped the folder")
        except HTTPError as error:
            assert error.code == 404

        with urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
            body = response.read().decode("utf-8")
            assert response.status == 200
            assert "AI's Light Bulb Moment!" in body
            assert "Host your websites - fast!" in body
            for name, value in SECURITY_HEADERS.items():
                assert response.headers[name] == value

        with urlopen(f"http://127.0.0.1:{port}/css/styles.css", timeout=5) as response:
            assert response.status == 200
            assert response.headers["X-Content-Type-Options"] == "nosniff"

        request = Request(f"http://127.0.0.1:{port}/css/", method="GET")
        try:
            urlopen(request, timeout=5)
            raise AssertionError("directory listing was allowed")
        except HTTPError as error:
            assert error.code == 404
            assert b"Page not found" in error.read()

        payload = json.dumps(
            {
                "name": "Avery Chen",
                "email": "avery@example.com",
                "organisation": "",
                "phone": "",
                "interest": "enterprise",
                "message": "Integrate a new build.",
                "company_website": "",
            }
        ).encode("utf-8")
        post = Request(
            f"http://127.0.0.1:{port}/api/enquiries",
            data=payload,
            headers={"content-type": "application/json"},
            method="POST",
        )
        with urlopen(post, timeout=5) as response:
            saved = json.loads(response.read().decode("utf-8"))
            assert response.status == 201
            assert saved["message"] == SUCCESS_MESSAGE
        stored = json.loads(store.read_text(encoding="utf-8"))
        assert stored["interest"] == "enterprise"
        assert stored["email"] == "avery@example.com"

        with urlopen(f"http://127.0.0.1:{port}/api/enquiries", timeout=5) as response:
            listed = json.loads(response.read().decode("utf-8"))
            assert response.status == 200
            assert listed["enquiries"][0]["email"] == "avery@example.com"
            assert listed["enquiries"][0]["interest"] == "Enterprise"
        note = json.dumps({"id": stored["sk"], "comment": "Replied.", "status": "complete"}).encode("utf-8")
        update = Request(
            f"http://127.0.0.1:{port}/api/enquiries/update",
            data=note,
            headers={"content-type": "application/json"},
            method="POST",
        )
        with urlopen(update, timeout=5) as response:
            assert response.status == 200
            assert json.loads(response.read().decode("utf-8"))["ok"] is True

        blocked = Request(f"http://127.0.0.1:{port}/", data=b"{}", method="POST")
        try:
            urlopen(blocked, timeout=5)
            raise AssertionError("POST was allowed")
        except HTTPError as error:
            assert error.code == 405
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        os.environ.pop("CODIFIED_ENQUIRY_FILE", None)
