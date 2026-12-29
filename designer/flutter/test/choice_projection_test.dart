import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/projection.dart';

void main() {
  test('boolean selectors retain wire values and switches remain boolean', () {
    for (final type in ['bool', 'bool | None']) {
      final field = <String, dynamic>{
        'type': type,
        'control': type == 'bool' ? 'select' : 'nullable_select',
        'name': 'confirmed',
      };
      expect(inputKind(field), 'choice');
      expect(inputChoices(field), ['true', 'false']);
      final batch = fieldHints({
        'control': 'repeatable_record',
        'item_fields': [field],
      });
      expect(batch['item_fields'].single['choices'], ['true', 'false']);
      field['control'] = 'checkbox';
      expect(inputKind(field), 'bool');
      expect(inputChoices(field), isEmpty);
    }
    expect(
      inputChoices({
        'control': 'select',
        'choices': ['false', 'true'],
      }),
      ['false', 'true'],
    );
    expect(inputKind({'control': 'select'}), isNull);
  });
}
