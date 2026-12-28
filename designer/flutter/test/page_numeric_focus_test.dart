import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/pages.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'launch_actions_test.dart' show Session;
import 'page_image_test.dart' show project, tap;

const template = '/books/{book_id}';

Future<Session> open(
  WidgetTester t, {
  List<String>? allowed,
  bool keyed = true,
}) async {
  final s = Session();
  Future<Data> request(Data m) async => switch (m['op']) {
    'actors' => project,
    'open' => {
      'name': 'gallery',
      'revision': 'saved',
      'settings': 'app.py',
      'readonly': 'Read-only template.',
      'page_parameter': 'book_id',
      if (allowed != null) 'numeric_focus': allowed,
      'page': {
        'name': 'gallery',
        'route': template,
        'root': {
          'kind': 'column',
          'children': [
            {
              'kind': 'heading',
              'properties': {
                'text': {'value': 'Reading notes'},
              },
            },
            {
              'kind': 'form',
              'target': 'annotate',
              'fields': ['note'],
              'properties': {
                if (keyed) 'key': {'value': 'review'},
              },
              'preview_inputs': [
                {'name': 'note', 'control': 'text', 'required': true},
              ],
            },
            {'kind': 'opaque'},
            {'kind': 'text'},
          ],
        },
      },
    },
    _ => s.call(m),
  };
  await t.pumpWidget(
    MaterialApp(
      home: Builder(
        builder: (context) => Scaffold(
          body: TextButton(
            onPressed: () => editPages(context, request, project, target: 3),
            child: const Text('Open'),
          ),
        ),
      ),
    ),
  );
  await tap(t, 'Open');
  return s;
}

void main() {
  for (final (choice, address) in [
    ('heading', '0.0'),
    ('Whole form', '0.1'),
    ('Field · note', '0.1/field/note'),
    ('Submit button', '0.1/action'),
    ('Result', '0.1/result'),
  ]) {
    testWidgets(
      'Numeric page reviews $choice at the requested book and asks again on cancel',
      (t) async {
        final s = await open(t, allowed: ['0.0', '0.1']);
        expect(find.text('Run app'), findsOneWidget);
        expect(find.text('Change route'), findsNothing);
        expect(find.text('Edit text'), findsNothing);
        expect(find.text('After success'), findsNothing);
        expect(find.text('Remove'), findsNothing);
        final parts = address.split('/');
        if (parts.length > 1) {
          await tap(t, 'Run focus · Whole form ▾');
          await tap(t, choice);
        }
        final label =
            'Run from component ${parts.first}${parts.length > 1 ? ' · ${parts.skip(1).join(' ')}' : ''}';
        expect(s.calls, isEmpty);
        for (final valid in [true, false]) {
          await tap(t, label);
          expect(find.text('7'), findsNothing);
          await t.enterText(
            find.descendant(
              of: find.byType(AlertDialog),
              matching: find.byType(TextField),
            ),
            '007',
          );
          await t.pumpAndSettle();
          await tap(t, 'Browser');
          expect(s.operations.last, 'runstatus');
          await t.enterText(
            find.descendant(
              of: find.byType(AlertDialog),
              matching: find.byType(TextField),
            ),
            '7',
          );
          await t.pumpAndSettle();
          final isForm = parts.first == '0.1';
          s.review = {
            'focus_node': address,
            'page_parameter': 'book_id',
            'page_template': template,
            'page_param': '7',
            'route': '/books/7',
            'name': 'gallery',
            'file': 'app.py',
            'target': 3,
            'kind': 'flutter_web',
            'approval': 'once',
            'sign_in': false,
            'page_context': {
              'opaque': true,
              'revision': 'saved',
              'focus': {
                'kind': isForm ? 'form' : 'heading',
                'key': valid ? (isForm ? 'review' : null) : 'stale',
                'section': null,
                'binding': null,
                'target': isForm ? 'annotate' : null,
                if (parts.length > 1) 'part': parts[1],
                if (parts.length > 2) 'field': parts[2],
              },
            },
          };
          await tap(t, 'Browser');
          expect(s.calls.last['focus_node'], address);
          expect(s.calls.last['page_param'], '7');
          expect(
            find.text('Trust and run'),
            valid ? findsOneWidget : findsNothing,
          );
          if (valid) {
            expect(find.text('$template · book_id = 7'), findsOneWidget);
            expect(find.text('Page /books/7'), findsOneWidget);
          }
          await tap(t, valid ? 'Cancel' : 'Close');
        }
        expect(s.operations, [
          'runstatus',
          'runreview',
          'runstatus',
          'runreview',
        ]);
      },
    );
  }
  for (final allowed in <List<String>?>[
    null,
    [],
    ['0.1', '0.2', '0.3'],
  ]) {
    testWidgets(
      'No implicit focus for unlisted, unkeyed or dynamic content with $allowed',
      (t) async {
        final s = await open(t, allowed: allowed, keyed: false);
        expect(find.text('Run app'), findsOneWidget);
        expect(find.textContaining('Run from component'), findsNothing);
        expect(find.textContaining('Run focus'), findsNothing);
        expect(s.calls, isEmpty);
      },
    );
  }
}
