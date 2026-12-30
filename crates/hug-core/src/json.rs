use serde::{
    de::{DeserializeSeed, Error, MapAccess, SeqAccess, Visitor},
    Deserializer,
};
use serde_json::Value;
use std::fmt;

// Deserializing a nested object directly into Value would silently keep
// only the last occurrence of each key. Visit every level before binding.
#[derive(Clone, Copy)]
struct UniqueKeys {
    dotted: bool,
}

impl<'de> DeserializeSeed<'de> for UniqueKeys {
    type Value = Value;

    fn deserialize<D: Deserializer<'de>>(self, decoder: D) -> Result<Value, D::Error> {
        decoder.deserialize_any(self)
    }
}

impl<'de> Visitor<'de> for UniqueKeys {
    type Value = Value;

    fn expecting(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("JSON with unique field names")
    }

    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Value, A::Error> {
        let mut fields = serde_json::Map::new();
        while let Some(key) = map.next_key::<String>()? {
            if !self.dotted && key.contains('.') {
                return Err(A::Error::custom(
                    "use nested objects instead of dotted keys",
                ));
            }
            let serde_json::map::Entry::Vacant(slot) = fields.entry(key) else {
                return Err(A::Error::custom("duplicate key"));
            };
            slot.insert(map.next_value_seed(self)?);
        }
        Ok(Value::Object(fields))
    }

    fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<Value, A::Error> {
        let mut items = Vec::new();
        while let Some(item) = seq.next_element_seed(self)? {
            items.push(item);
        }
        Ok(Value::Array(items))
    }

    fn visit_bool<E>(self, value: bool) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_i64<E>(self, value: i64) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_u64<E>(self, value: u64) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_f64<E>(self, value: f64) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_str<E>(self, value: &str) -> Result<Value, E> {
        Ok(value.into())
    }
    fn visit_unit<E>(self) -> Result<Value, E> {
        Ok(Value::Null)
    }
}

/// Decode nested JSON once, rejecting duplicate and dotted keys at any depth.
pub fn unique_json(bytes: &[u8]) -> serde_json::Result<Value> {
    decode(bytes, false)
}

/// Whole documents never use dotted field names for binding.
pub fn unique_document(bytes: &[u8]) -> serde_json::Result<Value> {
    decode(bytes, true)
}

fn decode(bytes: &[u8], dotted: bool) -> serde_json::Result<Value> {
    let mut decoder = serde_json::Deserializer::from_slice(bytes);
    let value = decoder.deserialize_any(UniqueKeys { dotted })?;
    decoder.end()?;
    Ok(value)
}
