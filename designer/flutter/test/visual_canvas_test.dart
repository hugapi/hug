import 'dart:async';

import 'package:flutter/services.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show visualSource, exportKey;

void main() {
  for (final undo in [true, false]) {
    testWidgets(
      'Saved membership review uses affected module and direction (undo $undo)',
      (t) async {
        t.view.devicePixelRatio = 1;
        t.view.physicalSize = const Size(1460, 1020);
        addTearDown(t.view.reset);
        final calls = <Data>[];
        const manual = {
          'included': ['other.py:stock'],
          'curated': true,
        };
        const automatic = {
          'included': ['other.py:stock', 'other.py:add'],
          'curated': false,
        };
        await t.pumpWidget(
          Studio(
            request: (msg) async {
              calls.add(msg);
              if (msg['op'] == 'project')
                return {
                  'ok': true,
                  'result': {
                    'version': 1,
                    'targets': <Data>[],
                    'adaptive': {
                      'history': undo ? 'undo' : 'redo',
                      'visual': visualSource(),
                    },
                  },
                };
              expect(msg, {'op': 'adaptive_undo'});
              return {
                'ok': true,
                'result': {
                  'diff': 'Changed membership',
                  'digest': 'review',
                  'membership': {
                    'scope': 'other.py',
                    'before': undo ? automatic : manual,
                    'after': undo ? manual : automatic,
                    'results': {
                      'other.py:stock': {
                        'after': ['other.py:add'],
                      },
                    },
                  },
                },
              };
            },
          ),
        );
        await t.pumpAndSettle();
        await t.tap(find.byTooltip(undo ? 'Undo' : 'Redo'));
        await t.pump();
        await t.pump(const Duration(milliseconds: 350));
        final dialog = find.byType(AlertDialog);
        expect(find.textContaining('Module · other.py'), findsOneWidget);
        expect(
          find.textContaining(
            undo
                ? 'Automatic reads for other.py:stock stop'
                : 'Opening the app can call other.py:stock.',
          ),
          findsOneWidget,
        );
        expect(
          find.textContaining(
            undo ? 'Removed from this view' : 'Added to this view',
          ),
          findsOneWidget,
        );
        expect(
          find.descendant(
            of: dialog,
            matching: find.textContaining('activities.py'),
          ),
          findsNothing,
        );
        await t.tap(find.text('Cancel'));
        await t.pumpAndSettle();
        expect(calls.length, 2);
      },
    );
  }

  testWidgets(
    'Awaiting a layout diff blocks late preview moves and keyboard activation',
    (t) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = const Size(1460, 1020);
      addTearDown(t.view.reset);
      final waiting = Completer<Data>();
      final calls = <Data>[];
      await t.pumpWidget(
        Studio(
          request: (r) async {
            calls.add(r);
            if (r['op'] == 'project')
              return {
                'ok': true,
                'result': {
                  'version': 1,
                  'targets': <Data>[],
                  'adaptive': {'visual': visualSource()},
                },
              };
            expect(r['op'], 'adaptive_layout');
            return waiting.future;
          },
        ),
      );
      await t.pumpAndSettle();
      await t.tap(find.byTooltip('Exclude Export activity'));
      await t.pumpAndSettle();
      final command = find.byTooltip('Exclude Create activity');
      final control = find.descendant(of: command, matching: find.byType(Icon));
      Focus.of(t.element(control.first)).requestFocus();
      await t.pumpAndSettle();
      await t.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await t.sendKeyEvent(LogicalKeyboardKey.keyS);
      await t.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await t.pump();
      expect(calls, hasLength(2));
      expect(find.byType(LinearProgressIndicator), findsOneWidget);
      final before = t.widget<VisualPreview>(find.byType(VisualPreview));
      before.onMove(before.blocks.first['id'], 2);
      await t.sendKeyEvent(LogicalKeyboardKey.enter);
      await t.pump();
      waiting.complete({'ok': false, 'error': 'Draft changed'});
      await t.pumpAndSettle();
      expect(
        t.widget<VisualPreview>(find.byType(VisualPreview)).blocks,
        before.blocks,
      );
      expect(command, findsOneWidget);
      expect(find.byTooltip('Restore Export activity'), findsOneWidget);
      expect(calls, hasLength(2));
    },
  );

  testWidgets('Project opens on editable layers and stale save retains draft', (
    t,
  ) async {
    t.view.devicePixelRatio = 1;
    t.view.physicalSize = const Size(1460, 920);
    addTearDown(t.view.resetPhysicalSize);
    addTearDown(t.view.resetDevicePixelRatio);
    final calls = <Data>[];
    Data success(Data result) => {'ok': true, 'result': result};
    await t.pumpWidget(
      Studio(
        request: (r) async {
          calls.add(r);
          switch (r['op']) {
            case 'project':
              return success({
                'version': 1,
                'targets': <Data>[],
                'adaptive': {'visual': visualSource()},
              });
            case 'adaptive_layout':
              if (!r.containsKey('digest'))
                return success({
                  'digest': 'snapshot',
                  'diff': '+Added heading',
                });
              return {'ok': false, 'error': 'Changed on disk'};
            default:
              throw StateError('Unexpected operation');
          }
        },
      ),
    );
    await t.pumpAndSettle();
    expect(calls.single['op'], 'project');
    expect(find.text('Project overview'), findsNothing);
    expect(find.text('Layers'), findsOneWidget);
    await t.tap(find.byTooltip('Exclude Export activity'));
    await t.pumpAndSettle();
    expect(find.byTooltip('Restore Export activity'), findsOneWidget);
    await t.tap(find.text('Add heading'));
    await t.pumpAndSettle();
    await t.enterText(
      find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == 'Heading text',
      ),
      'Field notes',
    );
    await t.pumpAndSettle();
    await t.tap(find.text('Review changes'));
    await t.pump();
    await t.pump(const Duration(milliseconds: 350));
    expect(find.text('+Added heading'), findsOneWidget);
    final review = calls.last;
    expect(review['visual']['blocks'].single['text'], 'Field notes');
    expect(review['organization']['hidden'], [exportKey]);
    expect(review.containsKey('digest'), isFalse);
    await t.tap(find.text('Save changes'));
    await t.pumpAndSettle();
    expect(calls.last, {...review, 'digest': 'snapshot'});
    expect(find.text('Changed on disk'), findsOneWidget);
    expect(find.text('Field notes'), findsWidgets);
    expect(calls.length, 3);
    await t.pumpWidget(const SizedBox());
  });

  for (final width in [360.0, 1280.0]) {
    testWidgets('A blank canvas at $width stays a draft until review and save', (
      t,
    ) async {
      t.view.devicePixelRatio = 1;
      t.view.physicalSize = Size(width, 745);
      addTearDown(t.view.resetDevicePixelRatio);
      addTearDown(t.view.resetPhysicalSize);
      final calls = <Data>[];
      final visual = visualSource();
      visual['tools'].remove(exportKey);
      visual['targets'].remove(exportKey);
      visual['unfinished'] = {'name': 'create_activity', 'body_line': 12};
      Data ok(Data data) => {'ok': true, 'result': data};
      bool firstAttempt = true;
      Future<Data> request(Data r) async {
        calls.add(r);
        switch (r['op']) {
          case 'project':
            return ok({'can_create': true, 'targets': <Data>[]});
          case 'sketch':
            if (r['mode'] == 'preview') {
              if (firstAttempt) {
                firstAttempt = false;
                return {'ok': false, 'error': 'Name conflict. Check the file.'};
              }
              return ok({
                'visual': {...visual, 'revision': '', 'sketch': true},
              });
            }
            if (r['mode'] == 'review') {
              return ok({
                'digest': 'approved',
                'diff': '+    raise NotImplementedError',
              });
            }
            return ok({'saved': true, 'target': 1});
          case 'rescan':
            return ok({
              'targets': <Data>[],
              'adaptive': {'visual': visual},
            });
          default:
            throw StateError('Unexpected operation');
        }
      }

      // A progress indicator remains active behind review and creation dialogs.
      Future<void> tap(String label) async {
        final button = find.text(label).first;
        await t.ensureVisible(button);
        await t.pump(const Duration(milliseconds: 350));
        await t.tap(button);
        await t.pump();
        await t.pump(const Duration(milliseconds: 400));
        await t.pump(const Duration(milliseconds: 350));
      }

      await t.pumpWidget(Studio(request: request));
      await t.pumpAndSettle();
      expect(find.text('New function'), findsOneWidget);
      await tap('Blank canvas');
      expect(find.text('Draft'), findsOneWidget);
      expect(find.text('Saved'), findsNothing);
      expect(calls.single['op'], 'project');
      await tap('Add collection');
      final name = find.byWidgetPredicate(
        (w) => w is TextField && w.decoration?.labelText == 'Record name',
      );
      await t.enterText(name, 'Activity');
      await t.pump();
      await tap('Open canvas');
      expect(find.text('Name conflict. Check the file.'), findsOneWidget);
      await tap('Add collection');
      expect(t.widget<TextField>(name).controller!.text, 'Activity');
      await tap('Update canvas');
      expect(find.text('Draft'), findsOneWidget);
      await tap('Review changes');
      await tap('Cancel');
      expect(calls.where((r) => r['mode'] == 'save'), isEmpty);
      expect(find.text('Edit collection'), findsOneWidget);
      await tap('Review changes');
      final review = calls.last;
      expect(review['mode'], 'review');
      await tap('Save changes');
      expect(calls[calls.length - 2], {
        ...review,
        'mode': 'save',
        'digest': 'approved',
        'acknowledged': true,
      });
      expect(calls.last['op'], 'rescan');
      expect(find.text('Implement create_activity'), findsOneWidget);
      expect(find.text('Saved'), findsOneWidget);
      await t.pumpWidget(const SizedBox());
    });
  }
}
