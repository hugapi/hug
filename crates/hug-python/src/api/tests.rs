use super::*;

fn example() -> Plan {
    let field = |name: &str, kind, nullable, default| Field {
        name: name.into(),
        kind,
        nullable,
        omit_if_missing: false,
        keyword_only: false,
        default,
    };
    Plan {
        name: "search".into(),
        doc: "Search by tags.".into(),
        fields: vec![
            field("filter.tags", Kind::Strings, false, None),
            field(
                "filter.access_KEY",
                Kind::Text,
                false,
                Some(json!("private")),
            ),
            field("monkey", Kind::Boolean, false, Some(json!(false))),
            field(
                "sort",
                Kind::Choices(vec!["date".into()]),
                true,
                Some(Value::Null),
            ),
        ],
    }
}

#[test]
fn get_uses_dotted_query_keys_and_repeated_array_values() {
    let op = operation(
        &example(),
        &Operands::new(),
        "get",
        "/search",
        json!({"type":"integer"}),
        Some(100),
    );
    assert!(op.get("requestBody").is_none());
    assert!(op["responses"].get("415").is_none());
    assert_eq!(
        op["responses"]["200"]["content"]["application/json"]["schema"]["type"],
        "integer"
    );
    assert_eq!(op["x-hug-timeout-ms"], 100);
    assert!(op["responses"].get("504").is_some());
    let parameters = &op["parameters"];
    assert_eq!(
        parameters[0],
        json!({
            "in":"query", "name":"filter.tags", "style":"form", "explode":true, "required":true,
            "schema":{"type":"array","items":{"type":"string"},"minItems":1,"maxItems":hug_core::MAX_ITEMS}
        })
    );
    assert_eq!(parameters[1]["name"], "filter.access_KEY");
    assert_eq!(parameters[1]["required"], false);
    assert!(!op.to_string().contains("private"));
    assert_eq!(parameters[2]["schema"]["default"], false);
    assert_eq!(parameters[3]["required"], false);
    assert_eq!(parameters[3]["schema"]["type"], "string");
    assert_eq!(parameters[3]["schema"]["enum"], json!(["date"]));
    assert!(parameters[3]["schema"].get("default").is_none());
}

#[test]
fn post_and_standalone_share_nested_body_without_sensitive_defaults() {
    let plan = example();
    let published = operation(&plan, &Operands::new(), "post", "/search", json!({}), None);
    let standalone =
        &schema(&plan, &Operands::new(), "/search", None, None)["paths"]["/search"]["post"];
    assert_eq!(standalone["operationId"], "search");
    assert_ne!(
        published["operationId"],
        operation(&plan, &Operands::new(), "get", "/search", json!({}), None)["operationId"]
    );
    assert_ne!(
        published["operationId"],
        operation(&plan, &Operands::new(), "post", "/find", json!({}), None)["operationId"]
    );
    assert!(published["responses"].get("504").is_none());
    assert!(published.get("parameters").is_none());
    assert_eq!(standalone["requestBody"], published["requestBody"]);
    assert_eq!(standalone["responses"], published["responses"]);
    for status in ["400", "403", "413", "415", "500", "503"] {
        assert!(standalone["responses"][status]["description"].is_string());
    }
    assert!(!standalone.to_string().contains("private"));
    let body = &published["requestBody"]["content"]["application/json"]["schema"];
    assert_eq!(body["required"], json!(["filter"]));
    let filter = &body["properties"]["filter"];
    assert_eq!(filter["required"], json!(["tags"]));
    assert_eq!(filter["properties"]["access_KEY"], json!({"type":"string"}));
    assert_eq!(
        body["properties"]["sort"],
        json!({"type":["string","null"], "enum":["date",null], "default":null})
    );
}
