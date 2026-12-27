import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const exampleForm = {
  'id': 'quote',
  'title': 'Shipping',
  'button': 'Calculate',
  'fields': [
    {'name': 'weight', 'kind': 'float', 'required': true},
    {'name': 'international', 'kind': 'bool', 'default': false},
    {
      'name': 'speed',
      'kind': 'choice',
      'choices': ['standard', 'express'],
      'default': 'standard',
    },
    {'name': 'note', 'kind': 'str', 'nullable': true, 'default': 'Hello'},
  ],
  'examples': [
    {
      'name': 'International',
      'inputs': {
        'weight': '10',
        'international': true,
        'speed': 'express',
        'note': null,
      },
    },
    {
      'name': 'Zero',
      'inputs': {'weight': '0'},
    },
  ],
};

void main() {
  testWidgets(
    'Loading never calls submit. Replacement restores omitted defaults and discards stale results.',
    (tester) async {
      final calls = <Map<String, dynamic>>[];
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: HugForm(
                form: exampleForm,
                submit: (values) async {
                  calls.add(values);
                  return {'result': 'Observed price'};
                },
              ),
            ),
          ),
        ),
      );
      Future<void> press(String label) async {
        await tester.ensureVisible(find.text(label).last);
        await tester.tap(find.text(label).last);
        await tester.pumpAndSettle();
      }

      String weight() => tester
          .widget<TextField>(find.byType(TextField).first)
          .controller!
          .text;
      await tester.enterText(find.byType(TextField).first, '17');
      await press('Load example');
      await press('International');
      await press('Keep draft');
      expect(weight(), '17');
      await press('Load example');
      await press('International');
      await press('Replace draft');
      expect(weight(), '10');
      expect(find.text('express'), findsOneWidget);
      expect(calls, isEmpty);
      await press('Calculate');
      expect(calls.single, {
        'weight': '10',
        'international': true,
        'speed': 'express',
        'note': null,
      });
      expect(find.text('Observed price'), findsOneWidget);
      await press('Load example');
      await press('Zero');
      expect(weight(), '0');
      expect(find.text('Observed price'), findsNothing);
      expect(calls.length, 1);
      await press('Calculate');
      expect(calls.last, {
        'weight': '0',
        'international': false,
        'speed': 'standard',
        'note': 'Hello',
      });
    },
  );
  testWidgets(
    'Inert studio previews never offer to load application examples',
    (tester) async {
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SingleChildScrollView(
              child: HugForm(
                form: exampleForm,
                inert: true,
                submit: (_) async => throw StateError('unexpected call'),
              ),
            ),
          ),
        ),
      );
      expect(find.text('Load example'), findsNothing);
    },
  );
}
