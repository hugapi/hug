import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:hug_flutter/visual_block.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_application_test.dart' show writer, records;

const _tool = {
  'kind': 'tool',
  'visual_block': true,
  'manual_visibility': true,
  'id': 'compose',
  'control': writer,
  'variants': {
    'narrow': {'visible': false},
  },
};
const _other = {'kind': 'text', 'id': 'tail', 'text': 'Unrelated'};
const _wide = Size(1024, 900);
const _small = Size(390, 820);

class _Fixture {
  final requests = <String>[];
  final response = Completer<Data>();
  Future<void> open(
    WidgetTester t,
    List<Data> nodes, {
    Size size = _wide,
    String kind = 'column',
  }) async {
    addTearDown(t.view.reset);
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = size;
    await t.pumpWidget(
      Application(
        request: (message) async {
          requests.add(message['action']);
          switch (message['action']) {
            case 'open':
              return {
                'root': {'kind': kind, 'children': nodes},
              };
            case 'submit':
              return response.future;
            case 'read':
              return {'rows': []};
            default:
              throw StateError('Unexpected request');
          }
        },
      ),
    );
    await t.pumpAndSettle();
  }
}

Future<void> _resize(WidgetTester t, Size size) async {
  t.view.physicalSize = size;
  await t.pumpAndSettle();
}

void main() {
  testWidgets(
    'Only initialized drafts park, offstage without focus or a layout slot',
    (t) async {
      final f = _Fixture();
      await f.open(t, [_tool, _other], size: _small);
      final top = t.getTopLeft(find.text('Unrelated'));
      expect(find.byType(TextField, skipOffstage: false), findsNothing);
      await _resize(t, _wide);
      await t.enterText(find.byType(TextField), 'Notes');
      final field = t.widget<EditableText>(find.byType(EditableText));
      expect(field.focusNode.hasFocus, isTrue);
      await _resize(t, _small);
      expect(find.text('Save'), findsNothing);
      expect(find.text('Notes', skipOffstage: false), findsOneWidget);
      expect(field.focusNode.hasFocus, isFalse);
      expect(t.getTopLeft(find.text('Unrelated')), top);
      await _resize(t, _wide);
      expect(find.text('Notes'), findsOneWidget);
      expect(
        t.widget<EditableText>(find.byType(EditableText)).controller,
        same(field.controller),
      );
      expect(f.requests, ['open']);
    },
  );
  for (final ok in [true, false]) {
    testWidgets(
      'Resize during submission pins pending and reviewed outcome (success $ok)',
      (t) async {
        final f = _Fixture();
        await f.open(t, [_tool, _other]);
        await t.enterText(find.byType(TextField), 'Notes');
        await t.tap(find.text('Save'));
        await _resize(t, _small);
        expect(find.text('Submitting…'), findsOneWidget);
        expect(find.text('Hide form and keep draft'), findsNothing);
        if (ok) {
          f.response.complete({'result': 'Saved'});
        } else {
          f.response.completeError(StateError('Lost reply'));
        }
        await t.pumpAndSettle();
        final outcome = find.textContaining(ok ? 'Saved' : 'Could not confirm');
        expect(outcome, findsOneWidget);
        await t.tap(find.text('Hide form and keep draft'));
        await t.pumpAndSettle();
        expect(outcome, findsNothing);
        await _resize(t, _wide);
        expect(outcome, findsOneWidget);
        expect(find.text('Notes'), findsOneWidget);
        expect(f.requests, ['open', 'submit']);
      },
    );
  }
  testWidgets(
    'Variants alone cannot hide an unchecked, linked or automatic tool',
    (t) async {
      final f = _Fixture();
      await f.open(t, [
        _tool,
        {..._tool, 'id': 'reader', 'control': records},
        {
          ..._tool,
          'id': 'raw',
          'manual_visibility': false,
          'control': {...writer, 'id': 'other', 'button': 'Other'},
        },
      ], size: _small);
      expect(find.text('Save'), findsOneWidget);
      expect(find.text('Other'), findsOneWidget);
      expect(find.text('Activities'), findsOneWidget);
      await _resize(t, _wide);
      await _resize(t, _small);
      expect(f.requests, ['open', 'read']);
    },
  );
  testWidgets(
    'Parking never restarts adjacent readers or takes sibling focus',
    (t) async {
      final f = _Fixture();
      await f.open(t, [
        _tool,
        {...writer, 'id': 'other', 'button': 'Other'},
        {...records, 'refresh': 'other'},
      ]);
      await t.enterText(find.byType(TextField).first, 'One');
      await t.enterText(find.byType(TextField).last, 'Two');
      final field = t.widget<EditableText>(find.byType(EditableText).last);
      await _resize(t, _small);
      expect(find.text('Save'), findsNothing);
      expect(find.text('Two'), findsOneWidget);
      expect(field.focusNode.hasFocus, isTrue);
      await _resize(t, _wide);
      expect(find.text('One'), findsOneWidget);
      expect(field.focusNode.hasFocus, isTrue);
      expect(f.requests, ['open', 'read']);
    },
  );
  testWidgets('Studio omits the matching inert placement only on the target', (
    t,
  ) async {
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: MediaQuery(
            data: const MediaQueryData(size: _small),
            child: HugVisualBlock(
              node: const {
                'kind': 'column',
                'children': [
                  {..._tool, 'form': writer},
                  _other,
                ],
              },
              decorate: (_, child) => child,
              render: (_) => throw StateError('Hidden preview rendered'),
            ),
          ),
        ),
      ),
    );
    expect(find.text('Unrelated'), findsOneWidget);
  });
}
