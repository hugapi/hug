import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_flutter/application.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  final source = [
    'def swatch(width=83):',
    for (var i = 0; i < 60; i++) '    # Step $i',
    '    # Omitted step 61 and all later steps.',
    '    return result_2.width',
  ].join('\n');

  for (final (layout, size, scale) in [
    ('desktop', const Size(1280, 720), 1.0),
    ('narrow', const Size(375, 540), 1.6),
    ('double text', const Size(390, 640), 2.0),
  ]) {
    testWidgets(
      'Review opens at the heading above the omission warning at $layout',
      (tester) async {
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
        final previews = <Data>[];
        Future<Data> request(Data message) async {
          if (message['action'] == 'open') {
            return {
              'explorer': <String, dynamic>{'workspace': true, 'modules': []},
            };
          }
          final command = message['request'] as Data;
          switch (command['op']) {
            case 'list':
              return {'ok': true, 'objects': []};
            case 'function_options':
              return {
                'ok': true,
                'objects': [],
                'options': <String, dynamic>{
                  'prefix': true,
                  'revision': 'story',
                  'results': ['result_2'],
                  'projections': ['raw'],
                  'inputs': [
                    for (var i = 0; i < 12; i++)
                      {
                        'id': '$i',
                        'label': 'Input $i',
                        'type': 'int',
                        'default': '83',
                      },
                  ],
                },
              };
            case 'function_preview':
              previews.add(command);
              return {'ok': true, 'source': source, 'digest': 'seen'};
            default:
              fail('Unexpected request $command');
          }
        }

        Future<void> tap(String label) async {
          final icon = find.byTooltip(label);
          await tester.tap(icon.evaluate().isEmpty ? find.text(label) : icon);
          await tester.pumpAndSettle();
        }

        await tester.pumpWidget(Application(request: request));
        await tester.pumpAndSettle();
        await tap('Objects');
        await tap('Save as function');
        tester.platformDispatcher.textScaleFactorTestValue = scale;
        await tester.pumpAndSettle();
        final last = find.byKey(const ValueKey('11'));
        await tester.ensureVisible(last);
        await tester.enterText(last, 'width');
        await tester.pumpAndSettle();
        await tap('Preview function');
        final viewport = tester.getRect(
          find
              .descendant(
                of: find.byType(AlertDialog),
                matching: find.byType(SingleChildScrollView),
              )
              .first,
        );
        expect(
          tester.getTopLeft(find.text('Review function')).dy,
          greaterThanOrEqualTo(viewport.top),
        );
        expect(
          tester.getBottomLeft(find.textContaining('Only steps before')).dy,
          lessThanOrEqualTo(viewport.bottom),
        );
        expect(previews.single['parameters'], {'11': 'width'});
        expect(previews.single['prefix'], true);
        final heading = find.text('Review function');
        expect(Focus.of(tester.element(heading)).hasPrimaryFocus, isTrue);
        await tester.sendKeyEvent(LogicalKeyboardKey.pageDown);
        await tester.pumpAndSettle();
        expect(tester.getTopLeft(heading).dy, lessThan(viewport.top));
        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.pumpAndSettle();
        final filename = find.descendant(
          of: find.byKey(const ValueKey('Python filename')),
          matching: find.byType(EditableText),
        );
        expect(filename.hitTestable(), findsOneWidget);
        expect(
          tester.widget<EditableText>(filename).focusNode.hasPrimaryFocus,
          isTrue,
        );
        await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
        await tester.pumpAndSettle();
        expect(Focus.of(tester.element(heading)).hasPrimaryFocus, isTrue);
        expect(heading.hitTestable(), findsOneWidget);
        final code = find.text(source);
        expect(tester.getBottomLeft(code).dy, greaterThan(viewport.bottom));
        for (
          var i = 0;
          i < 50 && tester.getBottomLeft(code).dy > viewport.bottom;
          i++
        ) {
          final before = tester.getBottomLeft(code).dy;
          await tester.sendKeyEvent(LogicalKeyboardKey.pageDown);
          await tester.pumpAndSettle();
          expect(tester.getBottomLeft(code).dy, lessThan(before));
        }
        expect(
          tester.getBottomLeft(code).dy,
          inInclusiveRange(viewport.top, viewport.bottom),
        );
        expect(find.text('Save function').hitTestable(), findsOneWidget);
        await tester.sendKeyEvent(LogicalKeyboardKey.escape);
        await tester.pumpAndSettle();
        expect(find.byType(AlertDialog), findsNothing);
      },
    );
  }
}
