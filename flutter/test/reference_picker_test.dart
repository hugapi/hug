import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:hug_flutter/controls.dart';
import 'package:material_ui/material_ui.dart';

const field = {
  'name': 'project',
  'label': 'Project',
  'kind': 'int',
  'reference': true,
  'required': true,
};
const form = {
  'kind': 'form',
  'id': 'add',
  'title': 'New session',
  'button': 'Save',
  'fields': [
    field,
    {'kind': 'str', 'name': 'notes', 'label': 'Notes'},
  ],
};
const options = {
  'items': [
    {'id': '1', 'label': 'Workshop'},
    {'id': '2', 'label': 'Workshop'},
  ],
  'next': 'page-token',
};

Future<void> press(WidgetTester tester, String caption) async {
  final target = find.text(caption);
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
  await tester.tap(target);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets(
    'Explicit search and pagination choose a stable ID without submitting',
    (tester) async {
      final calls = <Data>[];
      await tester.binding.setSurfaceSize(const Size(320, 760));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(
        Application(
          request: (message) async {
            calls.add(message);
            switch (message['action']) {
              case 'open':
                return {'root': form};
              case 'lookup':
                return message['page'] == null
                    ? options
                    : {
                        'items': [
                          {'id': '9223372036854775807', 'label': 'Workshop'},
                        ],
                      };
              case 'submit':
                return {
                  'errors': {'project': 'Select an existing project.'},
                };
              default:
                throw StateError('unexpected call');
            }
          },
        ),
      );
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'retain me');
      expect(calls, [
        {'action': 'open'},
      ]);
      await press(tester, 'Choose Project');
      expect(calls.last, {
        'action': 'lookup',
        'id': 'add',
        'field': 'project',
        'query': '',
      });
      expect(find.text('Workshop · ID 1'), findsOneWidget);
      expect(find.text('Workshop · ID 2'), findsOneWidget);
      expect(
        tester.widget<FilledButton>(find.byType(FilledButton)).onPressed,
        isNull,
      );
      await tester.enterText(find.byType(TextField).first, 'Work');
      await tester.pumpAndSettle();
      expect(calls.length, 2);
      expect(find.text('Workshop · ID 1'), findsNothing);
      await tester.testTextInput.receiveAction(TextInputAction.search);
      await tester.pumpAndSettle();
      expect(calls.last['query'], 'Work');
      await press(tester, 'Next page');
      expect(calls.last, {
        'action': 'lookup',
        'id': 'add',
        'field': 'project',
        'query': 'Work',
        'page': 'page-token',
      });
      await press(tester, 'Previous page');
      expect(calls.last, {
        'action': 'lookup',
        'id': 'add',
        'field': 'project',
        'query': 'Work',
      });
      expect(find.text('Previous page'), findsNothing);
      expect(find.text('Workshop · ID 9223372036854775807'), findsNothing);
      await press(tester, 'Next page');
      await press(tester, 'Workshop · ID 9223372036854775807');
      expect(find.text('retain me'), findsOneWidget);
      expect(calls.length, 6);
      await press(tester, 'Change Project');
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(find.text('Change Project'), findsOneWidget);
      await press(tester, 'Save');
      expect(calls.last, {
        'action': 'submit',
        'id': 'add',
        'values': {'project': '9223372036854775807', 'notes': 'retain me'},
      });
      expect(
        find.bySemanticsLabel('Select an existing project.'),
        findsOneWidget,
      );
      expect(
        find.bySemanticsLabel('Workshop · ID 9223372036854775807'),
        findsOneWidget,
      );
      expect(find.text('retain me'), findsOneWidget);
      expect(
        tester
            .widget<OutlinedButton>(
              find.widgetWithText(OutlinedButton, 'Change Project'),
            )
            .focusNode!
            .hasFocus,
        isTrue,
      );
    },
  );

  testWidgets(
    'Nullable choice survives null and is cleared on successful submit',
    (tester) async {
      final sent = <Data>[];
      await tester.pumpWidget(
        Application(
          request: (message) async {
            if (message['action'] == 'open') {
              return {
                'root': {
                  ...form,
                  'fields': [
                    {...field, 'nullable': true, 'required': false},
                  ],
                  'clear_on_success': ['project'],
                },
              };
            }
            if (message['action'] == 'lookup') return options;
            sent.add(message['values']);
            return {'result': 'Done'};
          },
        ),
      );
      await tester.pumpAndSettle();
      await press(tester, 'Use null for Project');
      await press(tester, 'Choose Project');
      await press(tester, 'Workshop · ID 2');
      await press(tester, 'Use null for Project');
      expect(find.text('Workshop · ID 2'), findsNothing);
      await press(tester, 'Use null for Project');
      expect(find.text('Workshop · ID 2'), findsOneWidget);
      await press(tester, 'Save');
      expect(find.text('Choose Project'), findsOneWidget);
      await press(tester, 'Use null for Project');
      await press(tester, 'Save');
      expect(sent, [
        {'project': '2'},
        {'project': null},
      ]);
    },
  );

  testWidgets('A canceled lookup cannot replace a later result or draft', (
    tester,
  ) async {
    final pending = Completer<Data>();
    var calls = 0;
    await tester.pumpWidget(
      Application(
        request: (message) async {
          if (message['action'] == 'open') return {'root': form};
          if (++calls == 1) return pending.future;
          return {'items': []};
        },
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Choose Project'));
    await tester.pump();
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    await press(tester, 'Choose Project');
    pending.complete(options);
    await tester.pumpAndSettle();
    expect(find.textContaining('No choices yet.'), findsOneWidget);
    expect(find.text('Workshop · ID 1'), findsNothing);
    expect(calls, 2);
  });

  testWidgets('Revocation closes the picker and removes the draft', (
    tester,
  ) async {
    final calls = <Data>[];
    await tester.pumpWidget(
      Application(
        request: (message) async {
          calls.add(message);
          if (message['action'] == 'open') return {'sign_in': '/private'};
          if (message['action'] == 'sign_in') {
            return {'access': 'current', 'root': form};
          }
          return {'denied': true, ...options};
        },
      ),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'token');
    await press(tester, 'Sign in');
    await tester.enterText(find.byType(TextField), 'private draft');
    await press(tester, 'Choose Project');
    expect(calls.last, {
      'action': 'lookup',
      'field': 'project',
      'id': 'add',
      'query': '',
      'access': 'current',
    });
    expect(find.textContaining('Access ended'), findsOneWidget);
    expect(find.text('private draft'), findsNothing);
    expect(find.text('Workshop · ID 1'), findsNothing);
    expect(find.text('Search'), findsNothing);
  });

  testWidgets(
    'Inert forms never request options. Invalid responses fail closed.',
    (tester) async {
      var calls = 0;
      final responses = <Data>[
        {'error': 'private error'},
        {
          'items': [
            {'id': '01', 'label': 'invalid value'},
          ],
        },
        {
          'items': [
            {'id': '2', 'label': 'duplicate'},
            {'id': '2', 'label': 'duplicate'},
          ],
        },
        {
          'items': List.generate(
            21,
            (i) => {'id': '${i + 1}', 'label': 'too many rows'},
          ),
        },
      ];
      Widget harness(bool inert) => MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: HugForm(
              form: form,
              inert: inert,
              lookup: (_, _, _) async => responses[calls++],
              submit: (_) async => throw StateError('unexpected write'),
            ),
          ),
        ),
      );
      await tester.pumpWidget(harness(true));
      await press(tester, 'Choose Project');
      expect(calls, 0);
      await tester.pumpWidget(harness(false));
      for (var i = 0; i < responses.length; i++) {
        await press(tester, i == 0 ? 'Choose Project' : 'Refresh choices');
        expect(find.textContaining('Could not load options'), findsOneWidget);
        expect(find.textContaining('private error'), findsNothing);
        expect(find.textContaining(' · ID '), findsNothing);
      }
      await tester.enterText(find.byType(TextField).first, 'a' * 101);
      await tester.pumpAndSettle();
      expect(find.textContaining('100 characters'), findsOneWidget);
      await press(tester, 'Search');
      expect(calls, responses.length);
    },
  );

  testWidgets(
    'Changing a relation on a row retains its observed key and revision',
    (tester) async {
      final calls = <Data>[];
      await tester.pumpWidget(
        Application(
          request: (message) async {
            calls.add(message);
            switch (message['action']) {
              case 'open':
                return {
                  'root': {
                    'kind': 'column',
                    'children': [
                      {
                        'kind': 'table',
                        'id': 'rows',
                        'title': 'History',
                        'columns': ['Entry', 'Project', 'Revision'],
                        'refresh': 'correct',
                        'edit': {
                          'id': 'correct',
                          'identity': 'entry',
                          'revision': 'revision',
                          'fields': {'entry': 0, 'project': 1, 'revision': 2},
                        },
                      },
                      {
                        'kind': 'form',
                        'id': 'correct',
                        'title': 'Correction',
                        'button': 'Apply',
                        'fields': [
                          {'name': 'entry', 'kind': 'int'},
                          field,
                          {'name': 'revision', 'kind': 'int'},
                        ],
                      },
                    ],
                  },
                };
              case 'read':
                return {
                  'rows': [
                    ['8', '7', '3'],
                  ],
                };
              case 'lookup':
                return options;
              case 'submit':
                return {'result': 'Saved'};
              default:
                throw StateError('unexpected call');
            }
          },
        ),
      );
      await tester.pumpAndSettle();
      await press(tester, 'Edit entry 8');
      expect(find.text('ID 7'), findsOneWidget);
      expect(calls.length, 2);
      await press(tester, 'Change Project');
      expect(calls.last, {
        'action': 'lookup',
        'field': 'project',
        'id': 'correct',
        'query': '',
      });
      await press(tester, 'Workshop · ID 2');
      await press(tester, 'Apply');
      expect(calls.where((m) => m['action'] == 'submit').single, {
        'action': 'submit',
        'id': 'correct',
        'values': {'project': '2', 'entry': '8', 'revision': '3'},
      });
    },
  );
}
