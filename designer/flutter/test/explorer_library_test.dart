import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/explorer.dart';
import 'package:hug_studio_flutter/projection.dart';
import 'package:material_ui/material_ui.dart';

import 'explorer_test.dart' show tap, click, size;

const catalog = {
  'module': 'parcel',
  'kind': 'project',
  'revision': 'r',
  'module_kind': 'package',
  'modules': [
    {'name': 'parcel.prices', 'kind': 'source'},
  ],
  'callables': [
    {
      'name': 'quote',
      'target': 'parcel.quote',
      'origin': 'parcel.prices.calculate',
      'evidence': 'reexport',
      'doc': 'Parcel weight',
      'signature': '(weight, /)',
      'fields': [
        {
          'name': 'weight',
          'binding': 'positional_only',
          'required': true,
          'stub_type': 'float',
        },
      ],
    },
  ],
};

const compiled = {
  'module': 'math',
  'kind': 'stdlib',
  'revision': 'r',
  'module_kind': 'compiled',
  'selected': 'sqrt',
  'callables': [
    {
      'name': 'sqrt',
      'target': 'math.sqrt',
      'origin': 'math.sqrt',
      'evidence': 'unverified',
    },
  ],
};
const verification = {
  'target': 'math.sqrt',
  'origin': 'math.sqrt',
  'source': 'stdlib',
};
const inspectConsent =
    'I trust this library for one import and signature check.';
const saveConsent =
    'I reviewed the Python change, imports, access and effects.';
const pages = {
  'pages': [
    {
      'path': 'desk.py',
      'page': 'desk',
      'route': '/desk',
      'guarded': true,
      'placements': [
        {
          'label': 'After title',
          'parent': [2],
          'index': 1,
        },
      ],
    },
  ],
};

Future<void> library(WidgetTester t, Request request) async {
  await t.pumpWidget(MaterialApp(home: LibraryExplorer(request: request)));
  await t.pumpAndSettle();
}

Future<void> pick(WidgetTester t, String label, String value) async {
  await click(t, label);
  await tap(t, find.text(value).last);
}

void main() {
  testWidgets(
    'Library search stays local and failed module loads preserve the list',
    (t) async {
      size(t, width: 360);
      final calls = <Data>[];
      await library(t, (action) async {
        calls.add(action);
        if (action['module'] != null)
          throw const FormatException('Module moved');
        return catalog;
      });
      await click(t, 'parcel.prices');
      expect(find.text('Module moved'), findsOneWidget);
      await t.enterText(find.byType(TextField), 'Parcel weight');
      await t.pumpAndSettle();
      expect(find.text('parcel.prices'), findsNothing);
      await click(t, 'quote');
      expect(
        find.textContaining('Origin · parcel.prices.calculate'),
        findsOneWidget,
      );
      expect(find.textContaining('positional only'), findsOneWidget);
      expect(find.textContaining('Type stub · float'), findsOneWidget);
      expect(calls, [
        {'op': 'library'},
        {'op': 'library', 'module': 'parcel.prices'},
      ]);
      await click(t, 'Back to module');
      expect(find.text('quote'), findsOneWidget);
    },
  );

  testWidgets(
    'Signature inspection asks once, never on browse, and expires on refresh',
    (t) async {
      size(t);
      final calls = <Data>[];
      await library(t, (action) async {
        calls.add(action);
        switch (action['op']) {
          case 'library':
            return compiled;
          case 'libraryinspectreview':
            return {
              ...verification,
              'approval': 'one',
              'review': 'Import can use the network.',
            };
          case 'libraryinspect':
            return {
              ...verification,
              'inspection': 'receipt',
              'fields': [
                {
                  'name': 'x',
                  'binding': 'positional_only',
                  'annotation': null,
                  'required': true,
                },
              ],
            };
          default:
            throw StateError('Unexpected operation');
        }
      });
      expect(calls, [
        {'op': 'library'},
      ]);
      await click(t, 'Inspect signature');
      expect(
        find.textContaining('Import can use the network.'),
        findsOneWidget,
      );
      expect(
        t
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Trust and inspect'),
            )
            .onPressed,
        isNull,
      );
      await click(t, 'Cancel');
      expect(calls.last, {
        'op': 'libraryinspectreview',
        'module': 'math',
        'name': 'sqrt',
        'revision': 'r',
      });
      await click(t, 'Inspect signature');
      await click(t, inspectConsent);
      await click(t, 'Trust and inspect');
      expect(calls.last, {
        'op': 'libraryinspect',
        'approval': 'one',
        'trust': true,
      });
      await pick(t, 'Type for x', 'float');
      expect(calls.length, 4);
      await tap(t, find.byTooltip('Refresh module'));
      expect(find.text('Type for x'), findsNothing);
      expect(find.text('Inspect signature'), findsOneWidget);
    },
  );

  testWidgets('Mismatched inspection review cannot authorize an import', (
    t,
  ) async {
    size(t);
    final calls = <Data>[];
    await library(t, (action) async {
      calls.add(action);
      if (action['op'] == 'library') return compiled;
      return {
        ...verification,
        'approval': 'old',
        'target': 'math.pow',
        'review': 'Wrong function',
      };
    });
    await click(t, 'Inspect signature');
    expect(find.textContaining('belongs to another function'), findsOneWidget);
    expect(find.text('Trust and inspect'), findsNothing);
    expect(calls.length, 2);
  });

  testWidgets(
    'Changing a guarded page during review cannot silently broaden access',
    (t) async {
      size(t);
      final calls = <Data>[];
      await library(t, (action) async {
        calls.add(action);
        switch (action['op']) {
          case 'library':
            return catalog;
          case 'librarypages':
            return pages;
          case 'libraryform':
            return {
              'file': 'desk.py',
              'page': 'desk',
              'guarded': false,
              'layout': {'route': '/desk'},
              'diff': 'Would become public',
              'digest': 'one',
              'review': ['Check access'],
            };
          default:
            throw StateError('Unexpected operation');
        }
      });
      await click(t, 'quote');
      await pick(t, 'Type for weight', 'float');
      await click(t, 'Add to page');
      await pick(t, 'New page', 'desk.py · desk · /desk · Guarded');
      await click(t, 'Review page');
      expect(find.text('Choose a placement.'), findsOneWidget);
      await pick(t, 'Placement', 'After title');
      await click(t, 'Review page');
      expect(find.textContaining('address or access changed'), findsOneWidget);
      expect(find.text('Save page'), findsNothing);
      expect(calls.last['destination'], {
        'kind': 'insert',
        'path': 'desk.py',
        'page': 'desk',
        'parent': [2],
        'index': 1,
      });
      expect(calls.last['mode'], 'review');
      expect(calls.length, 3);
    },
  );

  testWidgets(
    'Review names the re-export and exact Python. Undo needs a fresh acknowledgement',
    (t) async {
      size(t);
      final calls = <Data>[];
      await library(t, (action) async {
        calls.add(action);
        switch (action['op']) {
          case 'library':
            return catalog;
          case 'librarypages':
            return pages;
          case 'libraryform':
          case 'libraryundo':
            const identity = {'file': 'app.py', 'page': 'home'};
            if (action['acknowledged'] == true)
              return {...identity, 'reverse': 'token'};
            return {
              ...identity,
              'guarded': false,
              'layout': {'route': '/'},
              'diff': 'from parcel import quote',
              'digest': 'one',
              'review': ['Check imports'],
            };
          default:
            throw StateError('Unexpected operation');
        }
      });
      await click(t, 'quote');
      await pick(t, 'Type for weight', 'float');
      await click(t, 'Add to page');
      await t.enterText(
        find.widgetWithText(TextField, 'Heading'),
        'Price a parcel',
      );
      await click(t, 'Review page');
      final draft = calls.last;
      expect(draft['destination'], {
        'kind': 'new',
        'path': 'app.py',
        'page': 'home',
        'route': '/',
        'title': 'Price a parcel',
      });
      expect(draft['types'], {'weight': 'float'});
      expect(draft['mode'], 'review');
      expect(find.text('from parcel import quote'), findsOneWidget);
      expect(
        t
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Save page'),
            )
            .onPressed,
        isNull,
      );
      await click(t, saveConsent);
      await click(t, 'Save page');
      expect(calls.last, {
        ...draft,
        'mode': 'save',
        'digest': 'one',
        'acknowledged': true,
      });
      await tap(t, find.byTooltip('Undo page change'));
      expect(calls.last, {'op': 'libraryundo', 'token': 'token'});
      expect(
        t
            .widget<FilledButton>(
              find.widgetWithText(FilledButton, 'Save undo'),
            )
            .onPressed,
        isNull,
      );
      await click(t, saveConsent);
      await click(t, 'Save undo');
      expect(calls.last, {
        'op': 'libraryundo',
        'token': 'token',
        'digest': 'one',
        'acknowledged': true,
      });
      expect(find.byTooltip('Redo page change'), findsOneWidget);
    },
  );

  testWidgets(
    'Dragging a typed re-export opens the form without authorizing a save',
    (t) async {
      size(t);
      final calls = <Data>[];
      await library(t, (action) async {
        calls.add(action);
        switch (action['op']) {
          case 'library':
            return catalog;
          case 'librarypages':
            return pages;
          case 'libraryform':
            return {
              'file': 'app.py',
              'page': 'home',
              'guarded': false,
              'layout': {'route': '/'},
              'diff': 'Unverified change',
              'digest': '',
              'review': ['Check imports'],
            };
          default:
            throw StateError('Unexpected operation');
        }
      });
      await click(t, 'quote');
      final source = find.byTooltip('Drag quote to Add to page');
      expect(source, findsNothing);
      await pick(t, 'Type for weight', 'float');
      final anchor = t.getCenter(source);
      await t.dragFrom(anchor, t.getCenter(find.text('Add to page')) - anchor);
      await t.pumpAndSettle();
      expect(calls, [
        {'op': 'library'},
        {'op': 'librarypages'},
      ]);
      expect(find.text('New page'), findsOneWidget);
      await click(t, 'Review page');
      expect(find.textContaining('Incomplete review'), findsOneWidget);
      expect(find.text('Save page'), findsNothing);
      expect(calls.last['mode'], 'review');
      expect(calls.length, 3);
    },
  );

  testWidgets(
    'A checked origin can run once, then stop after changing selection',
    (t) async {
      size(t);
      final calls = <Data>[];
      Data status = {'running': false};
      await library(t, (action) async {
        calls.add(action);
        switch (action['op']) {
          case 'library':
            return catalog;
          case 'runstatus':
            return status;
          case 'libraryreview':
            return {
              'source': 'project',
              'origin': 'parcel.prices.calculate',
              'target': 'parcel.quote',
              'types': {'weight': 'float'},
              'kind': 'flutter_native',
              'approval': 'once',
              'review': 'Check imports.',
            };
          case 'libraryrun':
            return status = {
              'id': 'app',
              'kind': 'flutter_native',
              'target': 'parcel.quote',
              'running': true,
            };
          case 'stop':
            return status = {'running': false};
          default:
            throw StateError('Unexpected operation');
        }
      });
      await click(t, 'quote');
      await pick(t, 'Type for weight', 'float');
      expect(find.text('App status'), findsNothing);
      await click(t, 'Run app');
      await click(t, 'Desktop');
      expect(calls.last, {
        'op': 'libraryreview',
        'module': 'parcel',
        'name': 'quote',
        'revision': 'r',
        'surface': 'flutter_native',
        'types': {'weight': 'float'},
      });
      expect(
        find.textContaining('Defined by parcel.prices.calculate'),
        findsOneWidget,
      );
      await click(t, 'Trust and run');
      expect(calls.last, {
        'op': 'libraryrun',
        'approval': 'once',
        'trust': true,
      });
      await click(t, 'Close');
      await tap(t, find.byTooltip('Refresh module'));
      expect(find.text('Run app'), findsNothing);
      await click(t, 'App status');
      await click(t, 'Stop app');
      expect(calls.last, {'op': 'stop', 'id': 'app'});
      expect(calls.where((m) => m['op'] == 'libraryrun'), hasLength(1));
      await click(t, 'Close');
    },
  );
}
