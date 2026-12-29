import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/controls.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

Data preview(List<Data> fields, {Data selected = const {}}) {
  final names = [for (final field in fields) field['name'] as String];
  return projection({
    'name': 'convert',
    'fields': fields,
    'preview_choices': selected,
    'defaults': {
      'button': {'value': 'Convert'},
      'order': {'value': names},
      'fields': {
        for (final name in names)
          name: {
            'label': {'value': defaultCaption(name)},
            'hint': {'value': null},
          },
      },
    },
    'examples': [
      {
        'inputs': {'strict': false, 'private': 'from an example'},
      },
    ],
  }, {});
}

Data field(String name, String control, Object? value) => {
  'name': name,
  'control': control,
  'required': false,
  'preview_default': value,
};

void main() {
  testWidgets('Boolean defaults and null stay distinct in the inert preview', (
    tester,
  ) async {
    final form = preview([
      field('strict', 'checkbox', true),
      field('other', 'checkbox', false),
      field('enabled', 'nullable_checkbox', true),
      field('disabled', 'nullable_checkbox', false),
      field('absent', 'nullable_checkbox', null),
    ]);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: HugForm(
              form: form,
              inert: true,
              submit: (_) => fail('preview submitted'),
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    void check(String label, bool expected) {
      final tile = tester.widget<CheckboxListTile>(
        find.widgetWithText(CheckboxListTile, label),
      );
      expect(tile.value, expected, reason: label);
      expect(tile.onChanged, isNull);
    }

    check('Strict', true);
    check('Other', false);
    check('Enabled', true);
    check('Use null for Enabled', false);
    check('Disabled', false);
    check('Use null for Disabled', false);
    check('Use null for Absent', true);
    await tester.tap(find.text('Strict'));
    await tester.pumpAndSettle();
    check('Strict', true);
  });

  test(
    'Use public numeric text and resolved choices without evaluating defaults',
    () {
      final form = preview(
        [
          {...field('amount', 'number', '9007199254740993'), 'type': 'int'},
          field('rate', 'number', '0.25'),
          {...field('minimum', 'nullable_number', '0'), 'type': 'int | None'},
          {
            ...field('mode', 'nullable_select', null),
            'choices': ['slow', 'fast'],
          },
          field('private', 'text', 'private value'),
          {...field('computed', 'number', null), 'default': 'calculate()'},
          {...field('owner', 'number', '42'), 'reference': true},
          {...field('required', 'number', '42'), 'required': true},
        ],
        selected: {'mode': 1},
      );
      expect(
        [for (final f in form['fields']) f['default']],
        ['9007199254740993', '0.25', '0', 'fast', 'Example', 10, null, 10],
      );
    },
  );
}
