import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/main.dart';
import 'package:material_ui/material_ui.dart';

const board = {
  'kind': 'column',
  'children': [
    {'kind': 'heading', 'text': 'Neighborhood board'},
    {
      'kind': 'form',
      'id': 'compose',
      'title': 'New entry',
      'button': 'Post',
      'fields': [
        {'name': 'email', 'kind': 'str', 'label': 'Email'},
        {'name': 'message', 'kind': 'str', 'label': 'Message'},
      ],
      'clear_on_success': ['message'],
      'focus_on_success': 'message',
    },
    {
      'kind': 'table',
      'id': 'history',
      'title': 'Recent entries',
      'columns': ['Message'],
      'refresh': 'compose',
    },
  ],
};

const open = {'action': 'open'};
const read = {'action': 'read', 'id': 'history'};
const submit = {
  'action': 'submit',
  'id': 'compose',
  'values': {'email': 'reader@example.org', 'message': 'Hello'},
};

Future<void> compose(WidgetTester tester) async {
  await tester.enterText(find.byType(TextField).first, 'reader@example.org');
  await tester.enterText(find.byType(TextField).last, 'Hello');
  await tester.tap(find.text('Post'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('denial keeps the draft and only success triggers a read', (
    tester,
  ) async {
    final requests = <Data>[];
    var allow = false;
    await tester.pumpWidget(
      Application(
        request: (request) async {
          requests.add(request);
          return switch (request['action']) {
            'open' => {'root': board},
            'read' => {
              'rows': [
                if (allow) ['Hello'],
                ['Earlier post'],
              ],
            },
            'submit' =>
              allow ? {'result': 'Posted'} : {'error': 'Not allowed.'},
            _ => throw StateError('Unexpected action'),
          };
        },
      ),
    );
    await tester.pumpAndSettle();
    expect(requests, [open, read]);
    expect(find.text('Earlier post'), findsOneWidget);
    await compose(tester);
    expect(requests, [open, read, submit]);
    expect(find.text('Not allowed.'), findsOneWidget);
    expect(find.text('Hello'), findsOneWidget);
    allow = true;
    await tester.tap(find.text('Post'));
    await tester.pumpAndSettle();
    expect(requests, [open, read, submit, submit, read]);
    expect(find.text('Not allowed.'), findsNothing);
    expect(find.text('Posted'), findsOneWidget);
    expect(find.text('reader@example.org'), findsOneWidget);
    final message = tester.widget<TextField>(find.byType(TextField).last);
    expect(message.controller!.text, isEmpty);
    expect(message.focusNode!.hasFocus, isTrue);
    expect(find.text('Hello'), findsOneWidget);
    expect(find.text('Earlier post'), findsOneWidget);
  });

  testWidgets(
    'obsolete replies cannot replace newer rows and read failures never replay a write',
    (tester) async {
      final requests = <Data>[];
      final delayed = Completer<Data>();
      await tester.pumpWidget(
        Application(
          request: (request) async {
            requests.add(request);
            return switch (requests.length) {
              1 => {'root': board},
              2 => {
                'rows': [
                  ['Old row'],
                ],
              },
              3 => {'result': 'Posted'},
              4 => delayed.future,
              5 => {
                'rows': [
                  ['Restored'],
                ],
              },
              _ => throw StateError('private-canary'),
            };
          },
        ),
      );
      await tester.pumpAndSettle();
      await compose(tester);
      expect(requests, [open, read, submit, read]);
      await tester.tap(find.text('Refresh'));
      await tester.pumpAndSettle();
      expect(find.text('Restored'), findsOneWidget);
      delayed.complete({
        'rows': [
          ['Outdated'],
        ],
      });
      await tester.pumpAndSettle();
      expect(find.text('Outdated'), findsNothing);
      expect(find.text('Restored'), findsOneWidget);
      await tester.tap(find.text('Refresh'));
      await tester.pumpAndSettle();
      expect(find.text('Restored'), findsNothing);
      expect(
        find.text('Could not read entries. Try refreshing.'),
        findsOneWidget,
      );
      expect(find.textContaining('private-canary'), findsNothing);
      expect(find.text('Posted'), findsOneWidget);
      expect(requests, [open, read, submit, read, read, read]);
    },
  );

  testWidgets(
    'grid reflows and keyboard submission keeps both tools independent',
    (tester) async {
      Future<void> resize(double width) async {
        await tester.binding.setSurfaceSize(Size(width, 800));
        await tester.pumpAndSettle();
      }

      Future<void> press(LogicalKeyboardKey key) async {
        await tester.sendKeyEvent(key);
        await tester.pumpAndSettle();
      }

      addTearDown(() => tester.binding.setSurfaceSize(null));
      await resize(1100);
      final requests = <Data>[];
      final grid = {
        'kind': 'grid',
        'children': [
          for (final name in ['Double', 'Triple'])
            {
              'kind': 'form',
              'id': name,
              'title': name,
              'button': 'Run $name',
              'fields': [
                {'kind': 'int', 'name': 'amount', 'label': 'Amount'},
              ],
            },
        ],
      };
      await tester.pumpWidget(
        Application(
          request: (request) async {
            requests.add(request);
            return switch (request['id']) {
              'Double' => {'result': '20'},
              'Triple' => {'result': '36'},
              _ => {'root': grid},
            };
          },
        ),
      );
      await tester.pumpAndSettle();
      final first = find.byType(TextField).first;
      final last = find.byType(TextField).last;
      expect(tester.getTopLeft(first).dx, lessThan(tester.getTopLeft(last).dx));
      await tester.enterText(first, '10');
      await press(LogicalKeyboardKey.tab);
      await press(LogicalKeyboardKey.tab);
      expect(tester.widget<TextField>(last).focusNode!.hasFocus, isTrue);
      await tester.enterText(last, '12');
      expect(requests, [open]);
      await press(LogicalKeyboardKey.tab);
      await press(LogicalKeyboardKey.enter);
      expect(find.text('36'), findsOneWidget);
      await resize(320);
      expect(tester.getTopLeft(first).dx, tester.getTopLeft(last).dx);
      expect(tester.getTopLeft(first).dy, lessThan(tester.getTopLeft(last).dy));
      expect(tester.widget<TextField>(first).controller!.text, '10');
      await tester.tap(first);
      await press(LogicalKeyboardKey.tab);
      await press(LogicalKeyboardKey.space);
      await resize(1100);
      expect(find.text('36'), findsOneWidget);
      expect(find.text('20'), findsOneWidget);
      expect(tester.getTopLeft(first).dx, lessThan(tester.getTopLeft(last).dx));
      expect(requests, [
        open,
        {
          'action': 'submit',
          'id': 'Triple',
          'values': {'amount': '12'},
        },
        {
          'action': 'submit',
          'id': 'Double',
          'values': {'amount': '10'},
        },
      ]);
    },
  );
}
