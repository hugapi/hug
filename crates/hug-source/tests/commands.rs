use hug_source::{check, commands};
use std::{fs, path::Path};

#[test]
fn inspect_composed_functions_without_importing() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    fs::write(
        root.join(file),
        "import hug\nfrom ops import check as verify\napp=hug.Group()\napp.include(verify)\n",
    )
    .unwrap();
    fs::write(root.join("ops.py"),"import hug\nfrom fields import Strict\nraise AssertionError\n@hug.cli(result='status',defaults={'strict':False})\ndef check(strict: Strict=True): check = 1; raise AssertionError\n").unwrap();
    fs::write(root.join("fields.py"),"from typing import Annotated\nfrom hug import Option\nStrict=Annotated[bool,Option('-s',negative='--relaxed')]\n").unwrap();
    let report = commands(root, file).unwrap();
    let cmd = &report["commands"][0];
    assert_eq!(cmd["name"], "check");
    assert_eq!(cmd["result"], "status");
    assert_eq!(cmd["parameters"][0]["negative"], "--relaxed");
    assert_eq!(cmd["parameters"][0]["default"], false);
    assert!(check(&root.join(file)).unwrap().is_empty());
    fs::write(root.join("fields.py"), "Strict=compute()").unwrap();
    assert!(commands(root, file).is_err());
    assert!(check(&root.join(file))
        .unwrap()
        .iter()
        .any(|d| d.code == "HUG-GROUP-001"));
}

#[test]
fn reject_dynamic_and_ambiguous_declarations() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    let app = "import hug\napp=hug.Group()\n@hug.cli()\ndef run(value: str='private'): pass\napp.include(run)\n";
    fs::write(root.join(file), app).unwrap();
    assert!(!commands(root, file)
        .unwrap()
        .to_string()
        .contains("private"));
    for extra in [
        "run=other",
        "app.include(*extra)",
        "app.include(run)",
        "app.cli(run)",
    ] {
        fs::write(root.join(file), format!("{app}{extra}\n")).unwrap();
        assert!(commands(root, file).is_err(), "{extra}");
    }
}

#[test]
fn group_defaults_and_plain_commands_are_visible_without_imports() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    fs::write(root.join("ops.py"),"raise AssertionError\ndef check() -> bool: return False\ndef ready() -> bool: return True\ndef save() -> str: return 'ok'\n").unwrap();
    let app = r#"import hug
from ops import check, ready, save
app = hug.Group(cli_result="status")
child = hug.Group("sub", cli_result="silent")
app.cli(check, ready)
child.cli(save)
app.include(child)
app.cli("query", output="json")(check)
@app.cli(result="data")
def count() -> int: return 2
"#;
    fs::write(root.join(file), app).unwrap();
    let report = commands(root, file).unwrap();
    let rows = report["commands"].as_array().unwrap();
    let labels: Vec<_> = rows
        .iter()
        .map(|c| {
            (
                c["name"].as_str().unwrap(),
                c["result"].as_str().unwrap(),
                c["result_source"].as_str().unwrap(),
            )
        })
        .collect();
    assert_eq!(
        labels,
        [
            ("check", "status", "app"),
            ("ready", "status", "app"),
            ("sub save", "silent", "child"),
            ("query", "data", "output"),
            ("count", "data", "command")
        ]
    );
    assert!(check(&root.join(file)).unwrap().is_empty());
    for invalid in ["compute()", "'bad'"] {
        fs::write(root.join(file), app.replace("\"status\"", invalid)).unwrap();
        assert!(commands(root, file).is_err());
    }
}

#[test]
fn inherited_status_diagnostic_precedes_execution() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    for annotation in ["int", "'int'"] {
        fs::write(root.join(file),format!("import hug\napp=hug.Group(cli_result='status')\ndef count() -> {annotation}: raise AssertionError\napp.cli(count)\n")).unwrap();
        let findings = check(&root.join(file)).unwrap();
        assert!(findings.iter().any(|d| d.code == "HUG-CLI-001"
            && d.reason.contains("count")
            && d.reason.contains("app")
            && d.correction.contains("data")));
        assert!(commands(root, file).unwrap_err().contains("requires bool"));
    }
}

#[test]
fn package_exports_are_bounded_and_unambiguous() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    let file = Path::new("app.py");
    let package = root.join("ops");
    fs::create_dir(&package).unwrap();
    fs::write(
        root.join(file),
        "import hug\nfrom ops import check\napp=hug.Group()\napp.cli(check)\n",
    )
    .unwrap();
    let init = package.join("__init__.py");
    let valid = "raise AssertionError\nfrom .impl import verify as check\n";
    fs::write(&init, valid).unwrap();
    fs::write(package.join("impl.py"),"from typing import Annotated\nimport hug\n@hug.cli(result='status')\ndef verify(quiet:Annotated[bool,hug.Option(default=False)]=True)->bool:raise AssertionError\n").unwrap();
    let report = commands(root, file).unwrap();
    let cmd = &report["commands"][0];
    assert_eq!(cmd["name"], "verify");
    assert_eq!(cmd["result"], "status");
    assert_eq!(cmd["parameters"][0]["default"], false);
    assert_eq!(cmd["parameters"][0]["default_source"], "option");
    for bad in [
        "from . import check",
        "from .impl import *",
        "from .impl import verify as check\ncheck=other",
        "from .loop import check",
    ] {
        fs::write(package.join("loop.py"), "from . import check").unwrap();
        fs::write(&init, bad).unwrap();
        assert!(commands(root, file).is_err(), "{bad}");
    }
    fs::write(&init, valid).unwrap();
    fs::write(root.join("ops.py"), "def check():pass").unwrap();
    assert!(commands(root, file).is_err());
}

#[test]
fn signed_defaults_and_wrapped_declarations() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("app.py");
    fs::write(&file,"import hug\nfrom typing import Annotated\napp=hug.Group()\n@app.cli(defaults={'rate':+1.5})\ndef run(n:Annotated[int,hug.Option(default=-5)]=3,rate:float=0.0,offset:float=-2.25): pass\n").unwrap();
    let report = commands(dir.path(), &file).unwrap();
    let fields = &report["commands"][0]["parameters"];
    assert_eq!(fields[0]["default"], -5);
    assert_eq!(fields[1]["default"], 1.5);
    assert_eq!(fields[2]["default"], -2.25);
    assert!(check(&file).unwrap().is_empty());
    fs::write(&file,"import hug\napp=hug.Group()\n@wrap\n@hug.cli(provide={'_a':deny},result='status')\ndef run(_a=None)->bool: pass\napp.cli(run)\n").unwrap();
    assert!(commands(dir.path(), &file).unwrap_err().contains("wrapper"));
}

#[test]
fn competing_absolute_imports_and_external_policies_are_unresolved() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path();
    fs::create_dir(root.join("sub")).unwrap();
    let entry = Path::new("sub/app.py");
    fs::write(
        root.join(entry),
        "import hug\nfrom ops import run\napp=hug.Group(cli_result='status')\napp.cli(run)\n",
    )
    .unwrap();
    fs::write(root.join("sub/ops.py"), "def run() -> bool: return True").unwrap();
    assert!(commands(root, entry).is_ok());
    fs::write(root.join("ops.py"), "def run() -> int: return 1").unwrap();
    assert!(commands(root, entry)
        .unwrap_err()
        .contains("Ambiguous command import"));
    fs::remove_file(root.join("ops.py")).unwrap();
    fs::write(root.join("sub/impl.py"), "def run() -> bool: return True").unwrap();
    fs::write(
        root.join("sub/ops.py"),
        "import hug\nfrom impl import run\nhug.cli(result='silent')(run)\n",
    )
    .unwrap();
    assert!(commands(root, entry).unwrap_err().contains("external CLI"));
}

#[test]
fn standalone_metadata_is_inert_and_partial() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("tool.py");
    fs::write(&file,r#"import hug
from typing import Annotated, Literal
from pathlib import Path
raise AssertionError("never import")
def copy(source: Annotated[Path,hug.Argument(panel="Files")], *, mode: Annotated[Literal["fast","safe"],hug.Option("-m", panel="Modes")]="safe", jobs: int=1): raise AssertionError
copying=hug.Command(copy, options={"jobs":hug.Option(names=("-j","--jobs"), implicit=-1, choices=compute())})
"#).unwrap();
    let v = commands(dir.path(), &file).unwrap();
    let fields = &v["commands"][0]["parameters"];
    assert_eq!(fields[0]["positional"], true);
    assert_eq!(fields[0]["group"], "Files");
    assert_eq!(fields[1]["group"], "Modes");
    assert_eq!(fields[1]["short"], "-m");
    assert_eq!(fields[1]["choices"][1], "safe");
    assert_eq!(fields[2]["choices"]["unresolved"], true);
    assert_eq!(fields[2]["implicit"], -1);
    assert_eq!(fields[2]["names"][1], "--jobs");
    assert!(!check(&file)
        .unwrap()
        .iter()
        .any(|d| d.code == "HUG-CLI-001"));
}

#[test]
fn standalone_mistakes_fail_inspection_and_check() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("tool.py");
    for (decorator, options, expected) in [
        ("", r#""jbos":Option("-j")"#, "jbos"),
        (
            "",
            r#""jobs":Option("-j"),"count":Option("-j")"#,
            "Duplicate flag",
        ),
        ("", r#""jobs":Option(env="JOBS")"#, "env"),
        ("", r#""jobs":Option(group="Jobs", panel="More")"#, "panel"),
        ("@hug.cli(defaults={'jobs': 2})\n", "", "policy"),
    ] {
        fs::write(&file,format!("import hug\nfrom hug import Command, Option\n{decorator}def run(jobs: int=1, count: int=1): pass\ncmd=Command(run, options={{{options}}})\n")).unwrap();
        assert!(commands(dir.path(), &file).unwrap_err().contains(expected));
        assert!(
            check(&file)
                .unwrap()
                .iter()
                .any(|d| d.code == "HUG-CLI-001"),
            "{expected}"
        );
    }
}

#[test]
fn group_rejects_standalone_metadata_before_invocation() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("app.py");
    for (before, after) in [("@app.cli('run')\n", ""), ("", "app.cli(run)\n")] {
        fs::write(&file,format!("import hug\nfrom typing import Annotated\napp=hug.Group()\n{before}def run(jobs: Annotated[int,hug.Option('-j',implicit=-1)]=1): pass\n{after}")).unwrap();
        assert!(commands(dir.path(), &file)
            .unwrap_err()
            .contains("implicit"));
        assert!(check(&file)
            .unwrap()
            .iter()
            .any(|d| d.code == "HUG-CLI-001"));
    }
}

#[test]
fn unpacked_keyword_schema_is_checked_without_importing() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("app.py");
    let source = r#"import hug
from typing import Annotated, NotRequired, Required, TypedDict, Unpack
raise AssertionError("never import")
class Inputs(TypedDict, total=False):
    files: Required[Annotated[list[str], hug.Argument()]]
    limit: Annotated[int, hug.Option("-l")]
    quiet: NotRequired[bool]
def run(**options: Unpack[Inputs]): raise AssertionError
command = hug.Command(run, help={"Settings":{"limit":"Maximum count", "quiet":build()}})
"#;
    fs::write(&file, source).unwrap();
    let report = commands(dir.path(), &file).unwrap();
    let fields = &report["commands"][0]["parameters"];
    assert_eq!(fields[0]["required"], true);
    assert_eq!(fields[0]["positional"], true);
    assert_eq!(fields[1]["required"], false);
    assert_eq!(fields[1]["group"], "Settings");
    assert_eq!(fields[1]["help"], "Maximum count");
    assert_eq!(fields[1]["short"], "-l");
    assert_eq!(fields[2]["help"]["unresolved"], true);
    assert!(check(&file).unwrap().is_empty());
    for (old, new) in [
        ("Unpack[Inputs]", "dict"),
        ("TypedDict, total=False", "Other"),
        ("total=False", "total=compute()"),
        ("\"limit\":", "\"limti\":"),
        ("quiet: NotRequired[bool]", "limit: bool"),
        ("hug.Option(\"-l\")", "hug.Option(\"-l\",help='again')"),
        (
            "from typing import",
            "Unpack = object()\nfrom typing import",
        ),
    ] {
        fs::write(&file, source.replace(old, new)).unwrap();
        assert!(commands(dir.path(), &file).is_err(), "{new}");
        assert!(
            check(&file)
                .unwrap()
                .iter()
                .any(|d| d.code == "HUG-CLI-001"),
            "{new}"
        );
    }
}

#[test]
fn standalone_command_reads_inline_help_without_execution() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("app.py");
    let source = r#"from hug import Command, Option
from typing import Annotated
raise AssertionError
def run(limit: Annotated[int, Option("-l"), "Maximum"], quiet: Annotated[bool, "Silent"] = False): pass
cmd = Command(run, section_starts={"limit": "Settings"})
"#;
    fs::write(&file, source).unwrap();
    let report = commands(dir.path(), &file).unwrap();
    let fields = &report["commands"][0]["parameters"];
    assert_eq!(fields[0]["help"], "Maximum");
    assert_eq!(fields[1]["help"], "Silent");
    assert_eq!(fields[1]["group"], "Settings");
    fs::write(
        &file,
        source.replace("Option(\"-l\")", "Option(help='again')"),
    )
    .unwrap();
    assert!(commands(dir.path(), &file)
        .unwrap_err()
        .contains("Duplicate"));
}

#[test]
fn imported_handlers_and_dynamic_options_are_unresolved() {
    let dir = tempfile::tempdir().unwrap();
    let file = dir.path().join("tool.py");
    fs::write(
        &file,
        r#"import hug
from typing import Optional
from handlers import run, OPTIONS
def local(name: Optional[str] = None): raise AssertionError
remote = hug.Command(run)
dynamic = hug.Command(local, options=OPTIONS)
simple = hug.Command(local)
"#,
    )
    .unwrap();
    let report = commands(dir.path(), &file).unwrap();
    let items = &report["commands"];
    assert_eq!(items[0]["unresolved"], "handler");
    assert_eq!(items[1]["unresolved"], "options");
    assert!(items[1]["parameters"].is_null());
    assert_eq!(items[2]["parameters"][0]["nullable"], true);
    assert!(!check(&file)
        .unwrap()
        .iter()
        .any(|d| d.code == "HUG-CLI-001"));
}

#[test]
fn passthrough_requires_one_explicit_text_list() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |params: &str| {
        fs::write(dir.path().join(file), format!("import hug\nfrom typing import Annotated\nraise AssertionError\napp=hug.Group()\n@app.cli()\ndef forward({params}): raise AssertionError\n")).unwrap();
        commands(dir.path(), file)
    };
    let args = "args: Annotated[list[str], hug.Argument(passthrough=True)]";
    let report = inspect(args).unwrap();
    let field = &report["commands"][0]["parameters"][0];
    assert_eq!(field["passthrough"], true);
    assert_eq!(field["positional"], true);
    for bad in [
        args.replace("list[str]", "list[int]"),
        args.replace("True", "compute()"),
        args.replace("True", "True, env='ARGS'"),
        format!("{args}, debug: bool=False"),
        format!("{args}, *, debug: bool=False"),
        format!("{args}, name: str"),
        format!("{args}, debug: Annotated[bool, hug.Option()]"),
        format!("{args}, debug: Annotated[bool | None, hug.Option()]=False"),
        format!("{args}, debug: Annotated[bool, hug.Option(prompt='Debug?')]=False"),
        format!("{args}, debug: Annotated[bool, hug.Option(parser=convert)]=False"),
        format!("{args}, debug: Annotated[bool, hug.Option(default_factory=make)]"),
        format!("{args}, debug: Annotated[bool, hug.Option()]=dynamic()"),
        format!("{args}, debug: Annotated[list[bool], hug.Option()]=[]"),
        format!("{args}, debug: Annotated[int, hug.Option(count=True)]=0"),
        format!("{args}, debug: Annotated[str, hug.Option()]='off'"),
        format!("{args}, {}", args.replace("args:", "more:")),
        format!("{args}=[]"),
        format!("*, {args}"),
    ] {
        assert!(inspect(&bad).is_err(), "{bad}");
    }
}

#[test]
fn passthrough_accepts_explicit_boolean_switches_without_importing() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    fs::write(
        dir.path().join(file),
        r#"import hug
from typing import Annotated
raise AssertionError
app = hug.Group()
@app.cli()
@hug.option("debug", "-d")
def forward(args: Annotated[list[str], hug.Argument(passthrough=True)],
            debug: bool = False, *, color: Annotated[bool, hug.Option()] = True):
    raise AssertionError
"#,
    )
    .unwrap();
    let report = commands(dir.path(), file).unwrap();
    let fields = &report["commands"][0]["parameters"];
    assert_eq!(fields[0]["passthrough"], true);
    assert_eq!(fields[1]["flag"], "-d");
    assert_eq!(fields[1]["default"], false);
    assert_eq!(fields[2]["negative"], "--no-color");
    assert_eq!(fields[2]["default"], true);
}

#[test]
fn choice_visibility_is_static_boolean_metadata() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |setting: &str| {
        fs::write(
            dir.path().join(file),
            format!(
                r#"import hug
from typing import Annotated, Literal
raise AssertionError
app = hug.Group()
@app.cli()
def color(value: Annotated[Literal["red", "green"], hug.Option(show_choices={setting})]):
    raise AssertionError
"#
            ),
        )
        .unwrap();
        commands(dir.path(), file)
    };
    let report = inspect("False").unwrap();
    assert_eq!(
        report["commands"][0]["parameters"][0]["show_choices"],
        false
    );
    assert!(inspect("compute()").is_err());
}

#[test]
fn negative_only_switches_do_not_advertise_generated_flags() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |options: &str, standalone: bool| {
        let (decorator, registration) = if standalone {
            ("", "app = hug.Command(deploy)")
        } else {
            ("app = hug.CLI()\n@app.cli", "")
        };
        fs::write(dir.path().join(file),format!("import hug\nfrom typing import Annotated\nraise AssertionError\n{decorator}\ndef deploy(in_prod: Annotated[bool, hug.Option({options})]=True): raise AssertionError\n{registration}\n")).unwrap();
        commands(dir.path(), file)
    };
    for standalone in [false, true] {
        let report = inspect("positive=False, negative=('--demo', '-d')", standalone).unwrap();
        let field = &report["commands"][0]["parameters"][0];
        assert_eq!(field["positive"], false);
        assert_eq!(field["negative"], "--demo");
        assert_eq!(field["negative_short"], "-d");
        assert!(!field.to_string().contains("--in-prod"));
        assert!(!field.to_string().contains("--no-in-prod"));
        for invalid in [
            "positive=False",
            "positive=make(), negative='-d'",
            "positive=False, short='-p', negative='-d'",
        ] {
            assert!(inspect(invalid, standalone).is_err(), "{invalid}");
        }
    }
}

#[test]
fn input_decorators_match_annotated_metadata_without_executing_code() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |program: &str| {
        fs::write(dir.path().join(file),format!("import hug\nfrom typing import Annotated\nfrom hug import option, argument\napp=hug.CLI()\nraise AssertionError\n{program}")).unwrap();
        commands(dir.path(), file).unwrap()
    };
    let decorated = inspect(
        r#"
@app.cli
@argument("source", env=("APP_SOURCE", "SOURCE"))
@hug.option("user_name", "--name", "-n", check=must_not_run())
@option(name="count", short="-c", clamp=(1, 10))
def copy(source:str="private", *, user_name:str, count:int=2): raise AssertionError
"#,
    );
    let annotated = inspect(
        r#"
@app.cli
def copy(source:Annotated[str,hug.Argument(env=("APP_SOURCE","SOURCE"))]="private", /, *,
         user_name:Annotated[str,hug.Option(names=("--name","-n"),check=must_not_run())],
         count:Annotated[int,hug.Option("-c",clamp=(1,10))]=2): raise AssertionError
"#,
    );
    assert_eq!(decorated, annotated);
    let fields = &decorated["commands"][0]["parameters"];
    assert_eq!(fields[0]["positional"], true);
    assert_eq!(fields[0]["env"][0], "APP_SOURCE");
    assert_eq!(fields[1]["flag"], "--name");
    assert_eq!(fields[1]["aliases"][0], "-n");
    assert_eq!(fields[2]["flag"], "--count");
    assert_eq!(fields[2]["short"], "-c");
    assert!(!decorated.to_string().contains("private"));

    let demo = inspect(
        r#"
@app.cli
@hug.option("in_prod", "--demo", "-d", positive=False)
def deploy(in_prod:bool=True): raise AssertionError
@app.cli
@option(None, "-s", positive=False)
def quiet(show:bool=True): raise AssertionError
"#,
    );
    let switches = &demo["commands"][0]["parameters"][0];
    assert_eq!(switches["negative"], "--demo");
    assert_eq!(switches["negative_short"], "-d");
    assert_eq!(demo["commands"][1]["parameters"][0]["negative_short"], "-s");
    for cmd in demo["commands"].as_array().unwrap() {
        assert!(cmd["parameters"][0].get("flag").is_none());
    }

    // A CLI positional does not make the Python parameter positional-only.
    assert_eq!(
        inspect("@app.cli\n@hug.argument('a')\ndef echo(a:str='private'): pass"),
        inspect("@app.cli\ndef echo(a:Annotated[str,hug.Argument()]='private'): pass"),
    );

    let inferred = inspect(
        r#"
@hug.option(None, "-n")
@app.cli
def greet(user_name:str): raise AssertionError
@hug.argument(env="APP_DAY")
@hug.cli()
def visit(day:str="Monday"): raise AssertionError
app.include(visit)
@option(negative="--reject")
def answer(accept:bool | None=None): raise AssertionError
app.cli(answer)
"#,
    );
    assert_eq!(inferred["commands"][0]["parameters"][0]["flag"], "-n");
    let day = &inferred["commands"][1]["parameters"][0];
    assert_eq!(day["env"], "APP_DAY");
    assert_eq!(day["positional"], true);
    assert_eq!(day["default_source"], "python");
    assert!(day.get("flag").is_none());
    assert_eq!(
        inferred["commands"][2]["parameters"][0]["negative"],
        "--reject"
    );
}

#[test]
fn input_decorators_reject_ambiguous_targets_and_duplicate_declarations() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    for (decorator, params) in [
        ("@hug.option()", ""),
        ("@hug.option()", "a:str,b:int"),
        ("@hug.argument(None)", "a:str,_b:int"),
        ("@hug.argument('b')", "a:str"),
        ("@hug.option('_a')", "_a:str"),
        ("@hug.option(dynamic())", "a:str"),
        ("@hug.option(*args)", "a:str"),
        ("@hug.option('a','-n',names=['-s'])", "a:str"),
        ("@hug.option('a','--name',short='-n')", "a:str"),
        ("@hug.option('a','--name','--name')", "a:str"),
        (
            "@hug.option('a','-f',positive=False,negative='--off')",
            "a:bool=True",
        ),
        ("@hug.option('a','-f','-d',positive=False)", "a:bool=True"),
        ("@hug.option('a','-f',positive=False)", "a:str='test'"),
        ("@hug.option('a','-f',positive=False)", "a:bool | None=None"),
        ("@hug.option('a','-n')\n@hug.argument('a')", "a:str"),
        ("@hug.option('a')", "a:Annotated[str,hug.Option()]"),
        ("@hug.option('a')", "a:Alias"),
        ("@hug.argument('a','help')", "a:str"),
        ("@hug.argument('a',short='-a')", "a:str"),
        ("", "*,a:Annotated[str,hug.Argument()]='private'"),
        ("@hug.argument('a')", "*,a:str='private'"),
        ("@hug.argument('a')", "*,a:str"),
    ] {
        fs::write(dir.path().join(file),format!("import hug\nfrom typing import Annotated\nAlias=Annotated[str,hug.Option()]\napp=hug.CLI()\n@app.cli\n{decorator}\ndef echo({params}): raise AssertionError\n")).unwrap();
        assert!(
            commands(dir.path(), file).is_err(),
            "{decorator} on {params}"
        );
    }
}

#[test]
fn commands_uses_only_the_keyword_label_without_loading_callbacks() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    fs::write(
        dir.path().join(file),
        r#"import hug
raise AssertionError
def setup(): raise AssertionError
app=hug.commands(setup)
sub=hug.commands(setup, name="repo", default=setup)
@sub.cli
def sync(): raise AssertionError
app.include(sub)
"#,
    )
    .unwrap();
    let report = commands(dir.path(), file).unwrap();
    assert_eq!(report["commands"][0]["name"], "repo sync");
    assert!(check(&dir.path().join(file)).unwrap().is_empty());
    assert_eq!(
        hug_source::resolve(dir.path(), "app.py:sync")
            .unwrap()
            .authored_surfaces,
        ["cli"]
    );
    for args in [
        "setup, other",
        "setup, callback=other",
        "require_command=False",
        "**settings",
        "*callbacks",
        "name=compute()",
    ] {
        fs::write(
            dir.path().join(file),
            format!("import hug\napp=hug.commands({args})\n@app.cli\ndef run(): pass\n"),
        )
        .unwrap();
        assert!(commands(dir.path(), file).is_err(), "{args}");
    }
}

#[test]
fn bounds_verify_effective_numeric_defaults_without_clamping() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    fs::write(
        dir.path().join(file),
        r#"import hug
from hug import bounds
raise AssertionError
app=hug.commands()
@app.cli(defaults={"age":18})
@bounds(ID=(0,1000),age=(18,None),score=(None,100),key=(-2.5,-2.5))
def rank(ID:int,age:int=0,score:float=0,key:float=-2.5): raise AssertionError
"#,
    )
    .unwrap();
    let report = commands(dir.path(), file).unwrap();
    let fields = &report["commands"][0]["parameters"];
    assert_eq!(
        fields[0]["bounds"]["limits"],
        serde_json::json!({"ge":0,"le":1000})
    );
    assert_eq!(fields[0]["bounds"]["scalar"], "int");
    assert!(fields[0].get("clamp").is_none());
    assert_eq!(fields[1]["bounds"]["limits"], serde_json::json!({"ge":18}));
    assert_eq!(fields[1]["default"], 18);
    assert_eq!(fields[2]["bounds"]["limits"], serde_json::json!({"le":100}));
    assert_eq!(fields[2]["bounds"]["scalar"], "float");
    assert_eq!(fields[3]["default"]["hidden"], true);
}

#[test]
fn shared_parser_preserves_signature_bindings_without_reading_converter() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    fs::write(
        dir.path().join(file),
        r#"import hug
raise AssertionError
class Color: pass
app=hug.commands()
@app.cli
@hug.parse(never_called(), "a", "b", "c", "d")
def paint(a:Color,b:Color="private",/,c:Color|None=None,*,d:Color): raise AssertionError
"#,
    )
    .unwrap();
    let report = commands(dir.path(), file).unwrap();
    let fields = report["commands"][0]["parameters"].as_array().unwrap();
    assert_eq!(fields.len(), 4);
    for (field, positional) in fields.iter().zip([true, true, false, false]) {
        assert_eq!(field["type"], "Color");
        assert_eq!(field["parser"], true);
        assert_eq!(field["positional"], positional);
    }
    assert_eq!(fields[2]["nullable"], true);
    assert!(!report.to_string().contains("private"));
}

#[test]
fn grouped_inputs_reject_ambiguous_names_invalid_ranges_and_invalid_defaults() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let reject = |marker: &str, param: &str| {
        fs::write(dir.path().join(file),format!("import hug\nfrom typing import Annotated\napp=hug.commands()\n@app.cli\n@hug.{marker}\ndef run({param}): pass\n")).unwrap();
        assert!(commands(dir.path(), file).is_err(), "{marker} {param}");
    };
    for marker in [
        "bounds()",
        "bounds((0,1))",
        "bounds(**values)",
        "bounds(other=(0,1))",
        "bounds(a=(1,))",
        "bounds(a=[1,2])",
        "bounds(a=(False,1))",
        "bounds(a=(None,None))",
        "bounds(a=(0.0,1))",
        "bounds(a=(2,1))",
        "bounds(a=(0,9223372036854775808))",
        "bounds(a=(low,high))",
        "parse(convert)",
        "parse(convert, name)",
        "parse(convert,'other')",
        "parse(convert,*names)",
        "parse(convert,'a','a')",
        "parse(convert,'a')\n@hug.option('a')",
        "parse(convert,'a')\n@hug.bounds(a=(0,1))",
    ] {
        reject(marker, "a:int");
    }
    for param in [
        "a:int=2",
        "a:int=True",
        "a:int=None",
        "a:int=compute()",
        "a:bool",
        "a:str",
        "a:list[int]",
        "a:int|None",
        "a:Annotated[int,hug.Range(ge=0)]",
    ] {
        reject("bounds(a=(0,1))", param);
    }
    reject("bounds(a=(0,1e999))", "a:float");
    reject("bounds(a=(9007199254740993,None))", "a:float");
    reject("bounds(a=(0,None))", "a:float=9007199254740993");
    reject("parse(convert,'_a')", "_a:int");
    reject("parse(convert,'a')", "a:Annotated[int,hug.Argument()]");
    fs::write(
        dir.path().join(file),
        r#"import hug
app=hug.commands()
@app.cli(defaults={"a": 3})
@hug.parse(convert, "a")
def run(a: int): pass
"#,
    )
    .unwrap();
    assert!(commands(dir.path(), file)
        .unwrap_err()
        .contains("typed default"));
}

#[test]
fn exact_switches_preserve_only_declared_spellings_without_imports() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    fs::write(
        dir.path().join(file),
        r#"
import hug
from hug import option
raise AssertionError
app = hug.CLI()
@app.cli
@hug.option("--force")
def run(confirm:bool=False): raise AssertionError
@app.cli
@option("--accept/--reject")
def answer(accept:bool | None=None): raise AssertionError
@app.cli
@hug.option("confirm", "--force/--no-force", "-f/-F")
def copy(source:str, confirm:bool=False): raise AssertionError
@app.cli
@option("/--demo", "/-d")
def deploy(in_prod:bool=True): raise AssertionError
@app.cli
@option(name="-q/-Q")
def output(quiet:bool=False): raise AssertionError
@app.cli
@option("--title", "-t")
def write(title:str): raise AssertionError
"#,
    )
    .unwrap();
    let report = commands(dir.path(), file).unwrap();
    let fields = |i: usize| &report["commands"][i]["parameters"];
    assert_eq!(fields(0)[0]["flag"], "--force");
    assert!(fields(0)[0].get("negative").is_none());
    assert_eq!(fields(1)[0]["flag"], "--accept");
    assert_eq!(fields(1)[0]["negative"], "--reject");
    assert_eq!(fields(2)[1]["flag"], "--force");
    assert_eq!(fields(2)[1]["aliases"][0], "-f");
    assert_eq!(fields(2)[1]["negative"], "--no-force");
    assert_eq!(fields(2)[1]["negative_short"], "-F");
    assert!(fields(3)[0].get("flag").is_none());
    assert_eq!(fields(3)[0]["positive"], false);
    assert_eq!(fields(3)[0]["negative"], "--demo");
    assert_eq!(fields(3)[0]["negative_short"], "-d");
    assert_eq!(fields(4)[0]["flag"], "-q");
    assert_eq!(fields(4)[0]["negative_short"], "-Q");
    assert!(fields(4)[0]["negative"].is_null());
    assert_eq!(fields(5)[0]["flag"], "--title");
    assert_eq!(fields(5)[0]["aliases"][0], "-t");
}

#[test]
fn exact_switches_reject_ambiguous_targets_and_conflicting_spellings() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |settings: &str, params: &str| {
        fs::write(dir.path().join(file), format!("import hug\napp=hug.CLI()\n@app.cli\n@hug.option({settings})\ndef answer({params}): raise AssertionError\n")).unwrap();
        commands(dir.path(), file)
    };
    for settings in [
        "'--yes','--answer'",
        "'--yes/--no-answer'",
        "'/--no-answer'",
    ] {
        assert!(inspect(settings, "answer:bool=False").is_ok(), "{settings}");
    }
    assert!(inspect("'answer','--no-source'", "source:str,answer:bool=True").is_ok());
    for settings in [
        "'answer','--source'",
        "'answer','--yes/--source'",
        "'answer','/--source'",
    ] {
        assert!(
            inspect(settings, "source:str,answer:bool=True").is_err(),
            "{settings}"
        );
    }
    assert!(inspect(
        "'answer','--yes/--no-answer'",
        "no_answer:str,answer:bool=True"
    )
    .is_err());
    for settings in [
        "'--yes/--answer'",
        "'/--answer'",
        "'--no-answer/--yes'",
        "'--no-answer'",
        "'--yes/--no','-y'",
        "'--yes','-y/-n'",
        "'--yes/--no','/-n'",
        "'--yes/'",
        "'--yes//--no'",
        "'/--no/-n'",
        "'--yes/--yes'",
        "'--yes/--no','-y/--no'",
        "'--yes/-y','-y/--no'",
        "'--yes/--no','--on/--off'",
        "'/--no-input'",
        "'--yes/-h'",
        "'--help/--no'",
        "'--version'",
        "'--yes/--traceback'",
        "'--completion'",
        "'--yes/--no_way'",
        "'-1/-n'",
        "'--yes',names=()",
        "'--yes',positive=True",
        "'--yes/--no',negative=False",
        "'--yes/--no',short='-y'",
        "'answer','--yes/--no',aliases=()",
        "'answer','--yes/--no',positive=False",
        "'answer','--yes/--no',names=('--on',)",
    ] {
        assert!(
            inspect(settings, "answer:bool=False").is_err(),
            "{settings}"
        );
    }
    for params in [
        "",
        "answer:bool=False,other:bool=True",
        "answer:bool",
        "answer:str='no'",
    ] {
        assert!(inspect("'--yes/--no'", params).is_err(), "{params}");
    }
    assert!(inspect("'answer','--yes/--no'", "answer:bool=False,no:bool=False").is_err());
}

#[test]
fn show_argument_default_preserves_literal_metadata_and_private_defaults() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |decorators: &str, params: &str| {
        fs::write(dir.path().join(file), format!("import hug\nfrom hug import show_argument_default\napp=hug.CLI()\nraise AssertionError\n@app.cli\n{decorators}\ndef send({params}): raise AssertionError\n")).unwrap();
        commands(dir.path(), file)
    };
    let args = "target:str, secret:str='private'";
    let explicit = inspect("@hug.argument('target', help='{default}')\n@hug.argument('secret', help='Destination {default}', env='MY_NAME')",args).unwrap();
    let compact = inspect("@hug.show_argument_default('target')\n@show_argument_default('secret', help='Destination', env='MY_NAME')",args).unwrap();
    assert_eq!(compact, explicit);
    assert!(!compact.to_string().contains("private"));
    for marker in [
        "@hug.argument",
        "@hug.option",
        "@hug.show_argument_default",
        "@show_argument_default",
    ] {
        let bare = inspect(marker, "name:str='owner'").unwrap();
        assert_eq!(
            bare,
            inspect(&format!("{marker}()"), "name:str='owner'").unwrap()
        );
        assert!(inspect(marker, args).is_err());
        assert!(inspect(&format!("{marker}\n@hug.argument()"), "name:str").is_err());
        assert!(!inspect(marker, "secret:str='private'")
            .unwrap()
            .to_string()
            .contains("private"));
    }
    let inferred = inspect("@hug.show_argument_default()", "name:str='owner'").unwrap();
    assert_eq!(
        inferred["commands"][0]["parameters"][0]["help"],
        "{default}"
    );
    for settings in [
        "help='{default}'",
        "help='Name {default}'",
        "help=compute()",
        "help=None",
        "help=True",
        "short='-n'",
        "'name','extra'",
    ] {
        assert!(
            inspect(
                &format!("@hug.show_argument_default({settings})"),
                "name:str"
            )
            .is_err(),
            "{settings}"
        );
    }
    assert!(inspect("@show_argument_default()", args).is_err());
    assert!(inspect("@hug.show_argument_default()\n@hug.argument()", "name:str").is_err());
}

#[test]
fn mounted_group_help_is_scoped_to_the_named_prefix() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let path = dir.path().join(file);
    let inspect = |source: &str| {
        fs::write(&path, source).unwrap();
        commands(dir.path(), file)
    };
    let source = r#"import hug
raise AssertionError
root = hug.CLI(panel="No parent", deprecated=True)
admin = hug.CLI("admin", panel="Operations")
users = hug.commands(prepare, name="users", panel="Utils and Configs", deprecated=True)
@users.cli
def create(): raise AssertionError
@users.cli
def delete(): raise AssertionError
admin.include(users)
root.include(admin)
"#;
    let report = inspect(source).unwrap();
    assert_eq!(
        report["groups"],
        serde_json::json!({
            "admin":{"panel":"Operations"},
            "admin users":{"panel":"Utils and Configs", "deprecated":true}
        })
    );
    assert_eq!(report["commands"][0]["name"], "admin users create");
    assert_eq!(report["commands"][1]["name"], "admin users delete");
    let plain = inspect(
        &source
            .replace(", panel=\"Operations\"", "")
            .replace(", panel=\"Utils and Configs\", deprecated=True", ""),
    )
    .unwrap();
    assert_eq!(plain, serde_json::json!({"commands":report["commands"]}));
    let defaults = inspect(
        &source
            .replace(", panel=\"Operations\"", ", panel=None")
            .replace(
                ", panel=\"Utils and Configs\", deprecated=True",
                ", deprecated=False",
            ),
    )
    .unwrap();
    assert_eq!(defaults, plain);
    let hidden = inspect(&source.replace(
        "hug.commands(prepare,",
        "hug.commands(prepare, hidden=True,",
    ))
    .unwrap();
    assert_eq!(hidden, report);
    assert!(inspect(&source.replace("hug.CLI(", "hug.Group(")).is_err());
}

#[test]
fn group_help_requires_literal_settings_and_consistent_sections() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |first: &str, second: &str| {
        fs::write(
            dir.path().join(file),
            format!(
                r#"import hug
root = hug.CLI()
one = hug.CLI("users", {first})
two = hug.commands(name="users", {second})
@one.cli
def create(): raise AssertionError
@two.cli
def delete(): raise AssertionError
root.include(one)
root.include(two)
"#
            ),
        )
        .unwrap();
        commands(dir.path(), file)
    };
    let settings = "panel='Outils 🔧', deprecated=True";
    let merged = inspect(settings, settings).unwrap();
    assert_eq!(merged["groups"]["users"]["panel"], "Outils 🔧");
    assert_eq!(merged["commands"].as_array().unwrap().len(), 2);
    for conflicting in [
        "",
        "panel=None, deprecated=False",
        "panel='Other'",
        "panel='Outils 🔧', deprecated=False",
    ] {
        assert!(inspect(settings, conflicting)
            .unwrap_err()
            .contains("Conflicting command help for users"));
    }
    for invalid in [
        "panel=compute()",
        "panel=False",
        "panel='  '",
        "panel='hidden\\nline'",
        "panel='hidden\\u200btext'",
        "deprecated=compute()",
        "deprecated=1",
        "deprecated=None",
    ] {
        assert!(inspect(invalid, "").is_err(), "{invalid}");
        assert!(inspect("", invalid).is_err(), "{invalid}");
    }
}

#[test]
fn inspect_required_and_bounded_counters_without_execution() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let read = |parameters: &str| {
        fs::write(
            dir.path().join(file),
            format!(
                "import hug\nfrom typing import Annotated\nfrom hug import Range\nraise AssertionError\napp=hug.CLI()\n@app.cli\ndef report({parameters}): raise AssertionError\n"
            ),
        )
        .unwrap();
        commands(dir.path(), file)
    };
    let report = read(
        "verbose: Annotated[int, hug.Option('-v', count=True), hug.Range(gt=0)], quiet: Annotated[int, Range(ge=0, lt=4), hug.Option(count=True)] = 0",
    )
    .unwrap();
    let params = &report["commands"][0]["parameters"];
    assert_eq!(params[0]["count"], true);
    assert_eq!(params[0]["positional"], false);
    assert!(params[0].get("default").is_none());
    assert_eq!(params[0]["bounds"]["limits"]["gt"], 0);
    assert_eq!(params[1]["default"], 0);
    assert_eq!(params[1]["bounds"]["limits"]["lt"], 4);
    assert_eq!(params[1]["bounds"]["limits"]["ge"], 0);
    for bad in [
        "float, hug.Option(count=True)",
        "int | None, hug.Option(count=True)",
        "int, hug.Option(count=True), Range(gt=0,lt=1)",
        "int, hug.Option(count=True), Range(lt=compute())",
        "int, hug.Option(count=True), Range(4)",
        "int, hug.Option(count=True), other.Range(gt=0)",
        "int, hug.Option(count=True), hug.Option(count=True)",
        "int, hug.Option(count=True), Range(gt=0), Range(lt=4)",
    ] {
        assert!(read(&format!("v: Annotated[{bad}]")).is_err(), "{bad}");
    }
    assert!(read("v: Annotated[int, hug.Option(count=True), Range(gt=0)] = 0").is_err());
}

#[test]
fn inspect_literal_counter_decorators_without_running_code() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let read = |markers: &str, params: &str| {
        fs::write(dir.path().join(file), format!(
            "import hug\nfrom hug import count\nraise AssertionError\napp=hug.CLI()\n@app.cli\n{markers}\ndef report({params}): raise AssertionError\n"
        )).unwrap();
        commands(dir.path(), file)
    };
    let report = read(
        "@hug.count('verbose','-v',minimum=1)\n@count('quiet',short='-q',maximum=3,env='LEVEL',help='Lower volume')",
        "verbose:int, quiet:int=0",
    ).unwrap();
    let params = &report["commands"][0]["parameters"];
    assert_eq!(params[0]["flag"], "--verbose");
    assert_eq!(params[0]["short"], "-v");
    assert_eq!(params[0]["bounds"]["limits"]["ge"], 1);
    assert!(params[0].get("default").is_none());
    assert_eq!(params[1]["count"], true);
    assert_eq!(params[1]["short"], "-q");
    assert_eq!(params[1]["env"], "LEVEL");
    assert_eq!(params[1]["help"], "Lower volume");
    assert_eq!(
        params[1]["bounds"]["limits"],
        serde_json::json!({"ge":0,"le":3})
    );
    assert_eq!(params[1]["default"], 0);
    let single = read("@hug.count('-v')", "verbose:int=0").unwrap();
    assert_eq!(single["commands"][0]["parameters"][0]["short"], "-v");
    for (args, params) in [
        ("'-h'", "v:int"),
        ("'-v','-q'", "v:int"),
        ("maximum=compute()", "v:int"),
        ("minimum=2,maximum=1", "v:int"),
        ("minimum=True", "v:int"),
        ("minimum=-1", "v:int"),
        ("maximum=1.5", "v:int"),
        ("", "v:float"),
        ("", "v:int|None"),
        ("", "v:int=-1"),
        ("", "v:int,q:int"),
        ("'other'", "v:int"),
        ("count=True", "v:int"),
        ("env=compute()", "v:int"),
    ] {
        assert!(
            read(&format!("@hug.count({args})"), params).is_err(),
            "{args}: {params}"
        );
    }
}

#[test]
fn file_suggestions_leave_public_arguments_as_text_without_importing() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |declaration: &str| {
        fs::write(
            dir.path().join(file),
            format!(
                "import hug\nfrom typing import Annotated, Literal\nfrom pathlib import Path\nraise AssertionError\napp = hug.CLI()\n@app.cli\n{declaration}: raise AssertionError\n"
            ),
        )
        .unwrap();
        commands(dir.path(), file)
    };
    for declaration in [
        "@hug.argument(suggest_files=True)\ndef read(source: str='private-default')",
        "def read(source: Annotated[str, hug.Argument(suggest_files=True)])",
    ] {
        let report = inspect(declaration).unwrap();
        let field = &report["commands"][0]["parameters"][0];
        assert_eq!(field["type"], "str");
        assert_eq!(field["positional"], true);
        assert_eq!(field["suggest_files"], true);
        assert!(field.get("path").is_none());
        assert!(!report.to_string().contains("private-default"));
    }
    for setting in [
        "compute()",
        "'yes'",
        "True, suggest=['word']",
        "True, path='file'",
        "True, exists=True",
        "True, readable=True",
        "True, writable=True",
        "True, resolve=True",
        "True, hidden=True",
        "True, show_choices=False",
        "True, env='ACCESS_TOKEN'",
        "True, parser=convert",
    ] {
        assert!(
            inspect(&format!(
                "@hug.argument(suggest_files={setting})\ndef read(source: str)"
            ))
            .is_err(),
            "{setting}"
        );
    }
    for parameter in [
        "secret: str",
        "source: int",
        "source: Path",
        "source: Literal['a', 'b']",
        "source: list[str]",
        "*, source: str",
    ] {
        assert!(
            inspect(&format!(
                "@hug.argument(suggest_files=True)\ndef read({parameter})"
            ))
            .is_err(),
            "{parameter}"
        );
    }
    assert!(inspect("def read(source: Annotated[str, hug.Option(suggest_files=True)])").is_err());
}

#[test]
fn stem_suggestions_resolve_only_public_named_file_references() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |markers: &str, params: &str| {
        fs::write(dir.path().join(file), format!(
            "import hug\nfrom typing import Annotated\nfrom pathlib import Path\nraise AssertionError\napp = hug.CLI()\n@app.cli\n{markers}\ndef save({params}): raise AssertionError\n"
        )).unwrap();
        commands(dir.path(), file)
    };
    let marker = "@hug.option('name', suggest_stem='output')";
    for params in [
        "*, output: hug.TextOutput, name: str",
        "*, output: hug.BinaryInput, name: str",
        "*, output: Path, name: str",
        "*, output: Annotated[str, hug.Option(path='file')], name: str",
    ] {
        let report = inspect(marker, params).unwrap();
        assert_eq!(
            report["commands"][0]["parameters"][1]["suggest_stem"],
            "output"
        );
    }
    let report = inspect(
        "@hug.option('output', '--destination', '-o')",
        "name: Annotated[str, hug.Option(suggest_stem='output')], output: hug.BinaryOutput",
    )
    .unwrap();
    assert_eq!(
        report["commands"][0]["parameters"][0]["suggest_stem"],
        "output"
    );

    for params in [
        "*, name: str",
        "output: Path, *, name: str",
        "*, output: str, name: str",
        "*, output: Path, name: int",
        "*, output: Annotated[str, hug.Option(path='directory')], name: str",
        "*, output: Annotated[Path, hug.Option(hidden=True)], name: str",
        "*, output: Annotated[Path, hug.Option(hide_input=True)], name: str",
        "*, output: Annotated[Path, hug.Option(env=('FILE', 'SECRET'))], name: str",
        "*, output: Annotated[Path, hug.Option(aliases=['--api-key'])], name: str",
    ] {
        assert!(inspect(marker, params).is_err(), "{params}");
    }
    for setting in [
        "compute()",
        "'missing'",
        "'secret'",
        "'output', hidden=True",
        "'output', show_choices=False",
        "'output', suggest=['red']",
        "'output', path=True",
        "'output', parser=convert",
        "'output', confirmation=True",
        "'output', env='ACCESS_TOKEN'",
    ] {
        assert!(
            inspect(
                &format!("@hug.option('name', suggest_stem={setting})"),
                "*, output: Path, secret: Path, name: str"
            )
            .is_err(),
            "{setting}"
        );
    }
}

#[test]
fn inspect_explicit_public_choice_errors_without_importing() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |declaration: &str| {
        fs::write(
            dir.path().join(file),
            format!(
                r#"import hug
from enum import StrEnum
from typing import Annotated, Literal
raise AssertionError
class Network(StrEnum):
    simple = "simple"
    conv = "conv"

app = hug.CLI()
@app.cli
{declaration}
"#
            ),
        )
        .unwrap();
        commands(dir.path(), file)
    };
    let report = inspect(
        "@hug.option(show_in_errors=True)\ndef train(network: Network=Network.simple): pass",
    )
    .unwrap();
    assert_eq!(
        report["commands"][0]["parameters"][0]["show_in_errors"],
        true
    );
    let report = inspect(
        "def train(network: Annotated[Literal['conv'], hug.Option(show_in_errors=False)]): pass",
    )
    .unwrap();
    assert_eq!(
        report["commands"][0]["parameters"][0]["show_in_errors"],
        false
    );
    let report = inspect(r#"@hug.argument("scoops", show_in_errors=True)
@hug.option("toppings", "--topping", show_in_errors=True)
def main(scoops: tuple[int, Literal["vanilla", "chocolate"]], toppings: list[Literal["nuts", "fudge"]]): pass"#).unwrap();
    let fields = &report["commands"][0]["parameters"];
    assert_eq!(fields[0]["show_in_errors"], true);
    assert_eq!(fields[0]["positional"], true);
    assert_eq!(fields[1]["show_in_errors"], true);
    assert_eq!(fields[1]["flag"], "--topping");
    for setting in [
        "compute()",
        "1",
        "True, hidden=True",
        "True, show_choices=False",
        "True, env='COLOR'",
        "True, prompt='Color'",
        "True, default_factory=make",
        "True, names=('--color', '--password')",
        "True, unknown=True",
    ] {
        let decl = format!(
            "@hug.option(show_in_errors={setting})\ndef main(color: Literal['red', 'blue']): pass"
        );
        assert!(inspect(&decl).is_err(), "{setting}");
    }
    for field in [
        "password: Network",
        "label: str",
        "count: tuple[int, int]",
        "name: list[str]",
        "network: Literal[compute()]",
        "flavor: list[Literal['mint', compute()]]",
    ] {
        let decl = format!("@hug.argument(show_in_errors=True)\ndef main({field}): pass");
        assert!(inspect(&decl).is_err(), "{field}");
    }
}

#[test]
fn public_choice_decorator_preserves_bindings_and_checks_every_target() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |decorators: &str| {
        fs::write(dir.path().join(file), format!(r#"import hug
from typing import Literal
raise AssertionError
app = hug.CLI()
@app.cli
{decorators}
def main(scoops: tuple[int, Literal["vanilla", "chocolate"]], toppings: list[Literal["nuts", "fudge"]], count: int): pass
"#)).unwrap();
        commands(dir.path(), file)
    };
    let reveal = "@hug.show_in_errors('scoops', 'toppings')";
    let flag = "@hug.option('toppings', '--topping')";
    for decorators in [format!("{reveal}\n{flag}"), format!("{flag}\n{reveal}")] {
        let report = inspect(&decorators).unwrap();
        let fields = &report["commands"][0]["parameters"];
        assert_eq!(fields[0]["show_in_errors"], true);
        assert_eq!(fields[0]["positional"], true);
        assert_eq!(fields[1]["show_in_errors"], true);
        assert_eq!(fields[1]["flag"], "--topping");
        assert!(fields[2].get("show_in_errors").is_none());
    }
    for decorators in [
        "@hug.show_in_errors()",
        "@hug.show_in_errors('scoops', 'unknown')",
        "@hug.show_in_errors('scoops', 'scoops')",
        "@hug.show_in_errors('count')",
        "@hug.show_in_errors('scoops')\n@hug.show_in_errors('scoops')",
        "@hug.show_in_errors('scoops')\n@hug.argument('scoops', show_in_errors=True)",
        "@hug.show_in_errors('toppings')\n@hug.option('toppings', hidden=True)",
        "@hug.show_in_errors('toppings')\n@hug.option('toppings', parser=parse)",
        "@hug.show_in_errors('toppings')\n@hug.option('toppings', env='SWEET')",
        "@hug.show_in_errors(key='scoops')",
        "@hug.show_in_errors(compute())",
    ] {
        let mut complete = decorators.to_string();
        if !decorators.contains("@hug.argument(") {
            complete.push_str("\n@hug.argument('scoops')");
        }
        if !decorators.contains("@hug.option(") {
            complete.push_str("\n@hug.option('toppings')");
        }
        assert!(inspect(&complete).is_err(), "{decorators}");
    }
}

#[test]
fn readable_file_expands_without_opening_a_path_or_importing_the_script() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |declaration: &str| {
        fs::write(
            dir.path().join(file),
            format!(
                r#"import hug
from pathlib import Path
from typing import Annotated
raise AssertionError
app = hug.CLI()
@app.cli
{declaration}
"#
            ),
        )
        .unwrap();
        commands(dir.path(), file)
    };
    for declaration in [
        "@hug.option(path='readable_file', resolve=True, show_in_errors=True)\ndef read(config: Path): pass",
        "def read(config: Annotated[Path,hug.Option(show_in_errors=True, resolve=True, path='readable_file')]): pass",
    ] {
        let report = inspect(declaration).unwrap();
        let field = &report["commands"][0]["parameters"][0];
        assert_eq!(field["path"], "file");
        for setting in ["exists", "readable", "resolve", "show_in_errors"] {
            assert_eq!(field[setting],true);
        }
    }
    for declaration in [
        "@hug.option(path='readable_file', show_in_errors=True, env='CONFIG')\ndef read(config: Path): pass",
        "@hug.option(path='readable_file', show_in_errors=True)\ndef read(config: Path='hidden'): pass",
        "@hug.option(path='readable_file', show_in_errors=True)\ndef read(config: int): pass",
        "@hug.option(path='readable_file', show_in_errors=True)\ndef read(password: Path): pass",
    ] {
        assert!(inspect(declaration).is_err(),"{declaration}");
    }
}

#[test]
fn initial_commands_use_plain_registration_and_require_a_mount_for_launchers() {
    let dir = tempfile::tempdir().unwrap();
    let root = &dir.path().canonicalize().unwrap();
    let file = Path::new("app.py");
    fs::write(
        root.join("ops.py"),
        "raise AssertionError\ndef greet(name: str): pass\n",
    )
    .unwrap();
    for constructor in [
        "hug.CLI(commands=[hello, lambda: None, send])",
        "hug.commands(setup, commands=(hello, lambda: None, send))",
    ] {
        let source = format!(
            r#"import hug
from ops import greet as hello
raise AssertionError("never import")
def setup(): raise AssertionError
@hug.option("private", hidden=True)
def send(private: str = "secret", size: int = 1): pass
app = {constructor}
"#
        );
        fs::write(root.join(file), &source).unwrap();
        for report in [
            commands(root, file).unwrap(),
            hug_source::command_docs(root, file).unwrap(),
        ] {
            let rows = report["commands"].as_array().unwrap();
            assert_eq!(rows.len(), 2);
            assert_eq!(rows[0]["name"], "greet");
            assert_eq!(rows[1]["name"], "send");
            assert!(!report.to_string().contains("secret"));
        }
        assert!(check(&root.join(file)).unwrap().is_empty());
        assert!(hug_source::mounted_command_flags(root, file).is_err());
        fs::write(root.join(file), format!("{source}hug.mount(app)\n")).unwrap();
        let flags = hug_source::mounted_command_flags(root, file).unwrap();
        assert_eq!(flags.len(), 2);
        assert!(flags["greet"].is_empty());
        assert_eq!(flags["send"], ["--size".to_owned()].into());
    }
}

#[test]
fn initial_commands_never_expose_a_partial_batch() {
    let dir = tempfile::tempdir().unwrap();
    let root = &dir.path().canonicalize().unwrap();
    let file = Path::new("app.py");
    let source = |batch: &str| {
        format!("import hug\ndef greet(): pass\napp=hug.CLI(commands={batch})\n@app.cli\ndef other(): pass\ndef later(): pass\nhug.mount(app)\n")
    };
    for batch in ["None", "[]", "()", "[lambda: None]"] {
        fs::write(root.join(file), source(batch)).unwrap();
        let report = commands(root, file).unwrap();
        assert_eq!(report["commands"].as_array().unwrap().len(), 1);
        assert_eq!(report["commands"][0]["name"], "other");
    }
    for batch in [
        "[greet, 1]",
        "[greet, None]",
        "[greet, greet]",
        "[greet, missing]",
        "[greet, later]",
        "(greet, *extra)",
        "[greet, build()]",
        "build()",
        "items",
        "{greet}",
        "'greet'",
    ] {
        fs::write(root.join(file), source(batch)).unwrap();
        assert!(commands(root, file).is_err(), "{batch}");
        assert!(hug_source::command_docs(root, file).is_err(), "{batch}");
        assert!(
            hug_source::mounted_command_flags(root, file).is_err(),
            "{batch}"
        );
    }
}

#[test]
fn suggestion_diagnostics_are_metadata_only() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |declaration: &str| {
        fs::write(dir.path().join(file), format!(
            "import hug\nraise AssertionError\ndef private_hook(ctx): raise AssertionError\napp=hug.CLI()\n@app.cli\n@hug.{declaration}\ndef invite(name: str): pass\n"
        )).unwrap();
        commands(dir.path(), file)
    };
    for marker in ["argument", "option"] {
        let report = inspect(&format!(
            "{marker}(suggest=['Amy'], on_suggest=private_hook)"
        ))
        .unwrap();
        assert_eq!(report["commands"][0]["parameters"][0]["on_suggest"], true);
        assert!(!report.to_string().contains("private_hook"));
        for settings in [
            "",
            "suggest=['Amy'], hidden=True,",
            "suggest=['Amy'], env='NAME',",
        ] {
            assert!(inspect(&format!("{marker}({settings} on_suggest=private_hook)")).is_err());
        }
    }
}

#[test]
fn numeric_markers_and_decorators_share_the_same_inert_bounds() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    for (declarations, params) in [
        (
            "",
            "a:Annotated[int,hug.Argument(bounds=(0,5))], b:Annotated[float,Option('-b',gt=-1.5,lt=3)]=2",
        ),
        (
            "",
            "a:Annotated[int,Argument(ge=0,le=5)], b:Annotated[float,hug.Option('-b',gt=-1.5,lt=3)]=2",
        ),
        (
            "@argument('a',ge=0,le=5)\n@hug.option('b','-b',gt=-1.5,lt=3)",
            "a:int,b:float=2",
        ),
        (
            "@hug.argument('a',bounds=(0,5))\n@option('b','-b',gt=-1.5,lt=3)",
            "a:int,b:float=2",
        ),
        (
            "",
            "a:Annotated[int,Argument(minimum=0,maximum=5,clamp=False)], b:Annotated[float,Option('-b',gt=-1.5,lt=3)]=2",
        ),
        (
            "@argument('a',minimum=0,le=5)\n@hug.option('b','-b',gt=-1.5,lt=3,clamp=False)",
            "a:int,b:float=2",
        ),
    ] {
        let source = format!(r#"import hug
from typing import Annotated
from hug import Argument, Option, argument, option
raise AssertionError
app=hug.commands()
@app.cli
{declarations}
def run({params}): raise AssertionError
"#);
        fs::write(dir.path().join(file), source).unwrap();
        let report = commands(dir.path(), file).unwrap();
        let fields = &report["commands"][0]["parameters"];
        assert_eq!(fields[0]["bounds"], serde_json::json!({"scalar":"int","limits":{"ge":0,"le":5}}));
        assert_eq!(fields[1]["bounds"], serde_json::json!({"scalar":"float","limits":{"gt":-1.5,"lt":3}}));
        assert_eq!(fields[0]["positional"],true);
        assert_eq!(fields[1]["positional"],false);
        assert_eq!(fields[1]["default"],2);
        for index in [0, 1] {
            assert!(fields[index].get("clamp").is_none());
        }
        assert!(check(&dir.path().join(file)).unwrap().is_empty());
    }
}

#[test]
fn inclusive_clamping_has_the_same_static_contract_as_a_pair() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |markers: &str, params: &str| {
        let source = format!(
            r#"import hug
from typing import Annotated
from hug import Argument, Option, argument, option
raise AssertionError("never import")
app = hug.CLI()
@app.cli
{markers}
def scale({params}): raise AssertionError
"#
        );
        fs::write(dir.path().join(file), source).unwrap();
        commands(dir.path(), file).unwrap()
    };
    let pair = inspect(
        "@hug.argument('a',clamp=(1,None))\n@option('b',clamp=(None,2.5))\n@option('c',clamp=(-1,3))",
        "a:int,b:float=1,c:int=0",
    );
    let fields = &pair["commands"][0]["parameters"];
    assert_eq!(fields[0]["clamp"], serde_json::json!([1, null]));
    assert_eq!(fields[1]["clamp"], serde_json::json!([null, 2.5]));
    assert_eq!(fields[2]["clamp"], serde_json::json!([-1, 3]));
    assert!(fields
        .as_array()
        .unwrap()
        .iter()
        .all(|f| f.get("bounds").is_none()));
    assert_eq!(
        pair,
        inspect(
            "@argument('a',minimum=1,clamp=True)\n@hug.option('b',clamp=True,maximum=2.5)\n@option('c',ge=-1,maximum=3,clamp=True)",
            "a:int,b:float=1,c:int=0",
        )
    );
    assert_eq!(
        pair,
        inspect(
            "",
            "a:Annotated[int,Argument(clamp=True,ge=1)],b:Annotated[float,hug.Option(maximum=2.5,clamp=True)]=1,c:Annotated[int,Option(minimum=-1,le=3,clamp=True)]=0",
        )
    );
}

#[test]
fn numeric_markers_reject_conflicts_unknown_values_and_invalid_defaults() {
    let dir = tempfile::tempdir().unwrap();
    let file = Path::new("app.py");
    let inspect = |prefix: &str, decorator: &str, param: &str| {
        let source = format!(
            "import hug\nfrom typing import Annotated\n{prefix}\napp=hug.commands()\n@app.cli\n{decorator}\ndef run({param}): pass\n"
        );
        fs::write(dir.path().join(file), source).unwrap();
        commands(dir.path(), file)
    };
    let report = inspect("", "@hug.option(bounds=(None,1))", "a:int=1").unwrap();
    assert_eq!(
        report["commands"][0]["parameters"][0]["bounds"]["limits"],
        serde_json::json!({"le":1})
    );
    assert!(inspect("int = custom", "@hug.option(ge=0)", "a:int").is_err());
    assert!(inspect("float = custom", "", "a:Annotated[float,hug.Option(gt=0)]").is_err());
    let reject = |decorator: &str, param: &str| {
        assert!(
            inspect("", decorator, param).is_err(),
            "{decorator} {param}"
        );
    };
    for settings in [
        "minimum=1,ge=1",
        "le=2,maximum=3",
        "minimum=1,gt=1",
        "lt=3,maximum=4",
        "minimum=2,maximum=1,clamp=True",
        "minimum=1,bounds=(0,2)",
        "clamp=True,bounds=(0,2)",
        "maximum=1,clamp=True,bounds=(0,2)",
        "clamp=(0,1),maximum=2",
        "minimum=0,clamp=True,clamp=False",
        "clamp=False,clamp=(0,1)",
        "clamp=(0,1),clamp=True",
        "clamp=True",
        "clamp=True,gt=0",
        "clamp=True,minimum=0,lt=3",
        "clamp=1,maximum=1",
        "clamp=compute(),minimum=1",
        "minimum=True",
        "maximum=compute(),clamp=True",
        "minimum=0.5,clamp=True",
        "maximum=1e999,clamp=True",
        "bounds=(0,None),ge=1",
        "bounds=(None,1),le=0",
        "gt=0,ge=1",
        "lt=1,le=0",
        "gt=0,clamp=(0,None)",
        "clamp=(0,None),bounds=(0,1)",
        "ge=0.5",
        "gt=0,lt=1",
        "gt=compute()",
        "ge=True",
        "lt=limit",
        "ge=1e999",
        "bounds=(None,None)",
        "ge=0,unknown=1",
        "**settings",
    ] {
        reject(&format!("@hug.argument({settings})"), "a:int");
        reject("", &format!("a:Annotated[int,hug.Option({settings})]"));
    }
    for param in [
        "a:str",
        "a:bool",
        "a:list[int]",
        "a:int|None",
        "a:int=0",
        "a:int=compute()",
        "a:float=9007199254740993",
    ] {
        reject("@hug.option(gt=0)", param);
    }
    reject("", "a:Annotated[int,hug.Range(ge=0),hug.Argument(le=5)]");
    reject(
        "",
        "a:Annotated[int,hug.Option(bounds=(0,5)),hug.Range(gt=1)]",
    );
    reject("", "a:Annotated[int,hug.Option(default=0,gt=0)]");
    reject("@hug.bounds(a=(1,5))\n@hug.option(le=3)", "a:int");
    reject("@hug.option(bounds=(None,1))", "a:int=2");
    for settings in ["clamp=True,minimum=0", "clamp=(0,1)"] {
        reject(
            "@hug.bounds(a=(1,5))",
            &format!("a:Annotated[int,hug.Option({settings})]"),
        );
    }
    reject("@hug.option(minimum=1,clamp=True)", "a:int=0");
    reject("@hug.option(minimum=1,clamp=True)", "a:str");
    reject("@hug.option(minimum=1,clamp=True)", "a:bool");
    reject(
        "@hug.option(minimum=1,clamp=True)",
        "a:float=9007199254740993",
    );
    reject("@hug.option(minimum=1,clamp=True,count=True)", "a:int");
}
