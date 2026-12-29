import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/main.dart' show Studio;
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'visual_design_test.dart' show visualSource, create, result, file;

const createName = 'create_activity', reader = 'activities';
const choose = 'Refresh connections',
    effect = 'After create_activity succeeds',
    review = 'Review Python',
    accept = 'Save changes';
const declaration = '+hug.refresh(activities, after=create_activity)';

Future<void> open(
  WidgetTester t,
  List<Data> calls, {
  bool linked = false,
  bool paged = false,
  bool hidden = false,
  bool reject = false,
  bool multiple = false,
}) async {
  t.view.devicePixelRatio = 1;
  t.view.physicalSize = const Size(1460, 1100);
  addTearDown(t.view.reset);
  String? history;
  await t.pumpWidget(
    Studio(
      request: (request) async {
        calls.add(request);
        if (request['op'] == 'adaptive_refresh' ||
            request['op'] == 'adaptive_undo') {
          final reversing = request['op'] == 'adaptive_undo';
          if (reject)
            return {
              'ok': false,
              'error': 'Changed on disk. Review the new file.',
            };
          if (!request.containsKey('digest')) {
            return {
              'ok': true,
              'result': {
                if (reversing) ...{
                  'refresh_history': true,
                  'scope': 'other.py',
                },
                'diff': linked
                    ? '-hug.refresh(activities, after=create_activity)'
                    : declaration,
                'digest': 'exact',
                'review': ['Approved source only'],
              },
            };
          }
          linked = !linked;
          history = linked ? 'undo' : 'redo';
          return {
            'ok': true,
            'result': {'saved': true},
          };
        }
        final source = visualSource();
        source['refresh'] = {
          'readers': [reader, if (multiple) 'export_activity'],
          'writers': [createName, 'export_activity'],
          'current': {
            if (linked) reader: [createName],
          },
        };
        source['results'] = {
          result: {
            'columns': ['title'],
            if (linked) 'after': [create],
            if (paged) 'page_size': 5,
          },
        };
        if (hidden) source['organization']['hidden'].add(create);
        return {
          'ok': true,
          'result': {
            'version': 1,
            'targets': <Data>[],
            'adaptive': {'visual': source, 'history': history},
          },
        };
      },
    ),
  );
  await t.pumpAndSettle();
  await click(t, find.widgetWithText(ListTile, 'Activities'));
}

bool enabled(WidgetTester t, String title) =>
    t
        .widget<FilledButton>(find.widgetWithText(FilledButton, title))
        .onPressed !=
    null;

void main() {
  testWidgets('A writer selects a reader, without offering self-links', (
    t,
  ) async {
    final calls = <Data>[];
    await open(t, calls, multiple: true);
    await click(t, find.widgetWithText(ListTile, 'Create activity'));
    await click(t, find.text(choose));
    await click(t, find.text('Read export_activity'));
    expect(find.text('After export_activity succeeds'), findsNothing);
    await click(t, find.text(effect));
    await click(t, find.text(review));
    expect(calls.last['reader'], 'export_activity');
    expect(calls.last['writers'], [createName]);
    await click(t, find.text('Cancel'));
    expect(calls.length, 2);
  });

  testWidgets('Layout drafts cannot be lost to a Python reload', (t) async {
    final calls = <Data>[];
    await open(t, calls);
    await click(t, find.byTooltip('Exclude Export activity'));
    expect(find.textContaining('Save or undo layout'), findsOneWidget);
    await click(t, find.text(choose));
    expect(find.text(review), findsNothing);
    expect(calls.length, 1);
  });

  testWidgets(
    'Reader calls require reviewed Python, acknowledgement, reload and reviewed inverse',
    (t) async {
      final calls = <Data>[];
      await open(t, calls);
      await click(t, find.text(choose));
      expect(enabled(t, review), isFalse);
      expect(find.textContaining('100'), findsOneWidget);
      await click(t, find.text(effect));
      await click(t, find.text(review));
      const request = {
        'op': 'adaptive_refresh',
        'scope': file,
        'visual_revision': 'reviewed',
        'reader': reader,
        'writers': [createName],
      };
      expect(calls.last, request);
      expect(find.text(declaration), findsOneWidget);
      expect(find.textContaining('Approved source only'), findsOneWidget);
      expect(enabled(t, accept), isFalse);
      await click(t, find.text('Cancel'));
      expect(calls.length, 2);
      await click(t, find.widgetWithText(ListTile, 'Create activity'));
      await click(t, find.text(choose));
      await click(t, find.text(effect));
      await click(t, find.text(review));
      await click(t, find.text('I reviewed the Python and reader calls.'));
      await click(t, find.text(accept));
      expect(calls[calls.length - 2], {
        ...request,
        'digest': 'exact',
        'acknowledged': true,
      });
      expect(calls.last, {'op': 'rescan'});
      expect(find.text('Show result activities'), findsOneWidget);
      for (final verb in ['Undo', 'Redo']) {
        await click(t, find.byTooltip(verb));
        expect(calls.last, {'op': 'adaptive_undo'});
        expect(find.textContaining('Approved source only'), findsOneWidget);
        expect(find.textContaining('other.py'), findsOneWidget);
        expect(enabled(t, '$verb Python'), isFalse);
        await click(t, find.text('I reviewed the Python and reader calls.'));
        await click(t, find.text('$verb Python'));
        expect(calls[calls.length - 2], {
          'op': 'adaptive_undo',
          'digest': 'exact',
          'acknowledged': true,
        });
        expect(calls.last, {'op': 'rescan'});
      }
    },
  );
  testWidgets(
    'Only a regular list can disconnect the last writer, with plan errors surfaced',
    (t) async {
      final calls = <Data>[];
      await open(t, calls, linked: true, reject: true);
      await click(t, find.text(choose));
      await click(t, find.text(effect));
      await click(t, find.text(review));
      expect(calls.last['writers'], isEmpty);
      expect(find.textContaining('Changed on disk'), findsOneWidget);
      expect(calls.length, 2);
    },
  );
  testWidgets('Paged readers keep a writer', (t) async {
    final calls = <Data>[];
    await open(t, calls, linked: true, paged: true);
    await click(t, find.text(choose));
    await click(t, find.text(effect));
    expect(enabled(t, review), isFalse);
    expect(find.textContaining('needs at least one'), findsOneWidget);
    await click(t, find.text('After export_activity succeeds'));
    expect(enabled(t, review), isTrue);
    expect(calls.length, 1);
  });
  testWidgets('Do not drop a link to an excluded writer', (t) async {
    final calls = <Data>[];
    await open(t, calls, linked: true, hidden: true);
    expect(find.text(choose), findsNothing);
    expect(calls.length, 1);
  });
}

// The canvas stays busy behind the review dialog. Advance its route
// animation without waiting for the indeterminate progress bar to settle.
Future<void> click(WidgetTester t, Finder control) async {
  await t.ensureVisible(control);
  await t.pump();
  await t.tapAt(t.getCenter(control));
  await t.pump();
  await t.pump(const Duration(milliseconds: 400));
  await t.pump();
}
