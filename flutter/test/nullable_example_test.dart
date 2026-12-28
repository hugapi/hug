import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets(
    'Nullable examples focus an enabled control and submit by keyboard',
    (tester) async {
      final calls = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: HugForm(
              form: const {
                'id': 'quote',
                'title': 'Quote',
                'button': 'Calculate',
                'fields': [
                  {
                    'name': 'enabled',
                    'label': 'Enabled',
                    'kind': 'bool',
                    'nullable': true,
                    'default': true,
                  },
                ],
                'examples': [
                  {
                    'name': 'Unset',
                    'inputs': {'enabled': null},
                  },
                  {
                    'name': 'Disabled',
                    'inputs': {'enabled': false},
                  },
                  {'name': 'Default', 'inputs': <String, dynamic>{}},
                ],
              },
              submit: (values) async {
                calls.add(values);
                return {'result': 'Observed'};
              },
            ),
          ),
        ),
      );

      Future<void> press(LogicalKeyboardKey key) async {
        await tester.sendKeyEvent(key);
        await tester.pumpAndSettle();
      }

      for (final (name, value) in [
        ('Unset', null),
        ('Disabled', false),
        ('Default', true),
      ]) {
        final count = calls.length;
        for (final label in ['Load example', name]) {
          await tester.tap(find.text(label));
          await tester.pumpAndSettle();
        }
        expect(calls, hasLength(count));
        expect(find.text('Observed'), findsNothing);
        final toggles = tester.widgetList<CheckboxListTile>(
          find.byType(CheckboxListTile),
        );
        expect(toggles.first.value, value == true);
        expect(toggles.first.onChanged != null, value != null);
        expect(toggles.last.value, value == null);
        expect(
          (value == null ? toggles.last : toggles.first).focusNode!.hasFocus,
          isTrue,
        );
        if (value != null) await press(LogicalKeyboardKey.tab);
        await press(LogicalKeyboardKey.tab);
        await press(LogicalKeyboardKey.enter);
        expect(calls, hasLength(count + 1));
        expect(calls.last, {'enabled': value});
        expect(find.text('Observed'), findsOneWidget);
      }
    },
  );
}
