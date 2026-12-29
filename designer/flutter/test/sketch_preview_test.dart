import 'dart:convert';
import 'dart:ui' show Tristate;

import 'package:flutter_test/flutter_test.dart';
import 'package:hug_studio_flutter/controls.dart';
import 'package:hug_studio_flutter/explorer.dart' show blankPlan;
import 'package:hug_studio_flutter/visual_design.dart';
import 'package:hug_studio_flutter/visual_preview.dart';
import 'package:material_ui/material_ui.dart';

const _signature = <String, dynamic>{
  'name': 'quote',
  'path': 'proposed.py',
  'result': 'float',
  'fields': [
    {
      'name': 'label',
      'kind': 'str',
      'nullable': false,
      'initial': {'kind': 'value', 'value': 'private default'},
    },
    {
      'name': 'express',
      'kind': 'bool',
      'nullable': false,
      'initial': {'kind': 'required'},
    },
  ],
};

Finder _slot(int pane, String id) => find.byKey(ValueKey('select:$pane:$id'));

class _Host {
  final model = VisualDesign(blankPlan({})['visual']);
  late StateSetter redraw;
  String? selection;

  Future<void> show(WidgetTester t) async {
    await t.binding.setSurfaceSize(const Size(1120, 860));
    addTearDown(() => t.binding.setSurfaceSize(null));
    await t.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: StatefulBuilder(
            builder: (context, update) {
              redraw = update;
              return VisualPreview(
                blocks: sketchPreview(model.preview),
                layout: model.layout,
                selected: selection,
                onMove: model.move,
                onSelect: (id) => update(() => selection = id),
              );
            },
          ),
        ),
      ),
    );
    await t.pumpAndSettle();
    await t.tap(find.text('Compare'));
    await t.pumpAndSettle();
  }
}

void main() {
  testWidgets('Unbound fields and result select across both inert previews', (
    t,
  ) async {
    final host = _Host();
    final model = host.model;
    final card = model.insert('card');
    final id = model.sketchForm(_signature);
    model.move(id, 0, parent: card);
    expect(model.blocks.single['id'], card);
    final before = jsonEncode(model.draft);
    await host.show(t);
    expect(find.byType(HugForm), findsNWidgets(2));
    expect(find.text('Unbound form'), findsNWidgets(2));
    expect(find.text('Result · float'), findsNWidgets(2));
    expect(find.text('Connect Python to run this form.'), findsNWidgets(2));
    for (final widget in t.widgetList<HugForm>(find.byType(HugForm))) {
      expect(widget.inert, isTrue);
      expect(widget.chooseFile, isNull);
      expect(widget.lookup, isNull);
      expect(widget.form['fields'], [
        {'name': 'label', 'label': 'label', 'kind': 'str', 'required': false},
        {
          'name': 'express',
          'label': 'express',
          'kind': 'choice',
          'required': true,
          'choices': ['true', 'false'],
        },
      ]);
    }
    final rendered = jsonEncode(sketchPreview(model.preview));
    for (final text in [
      'proposed.py',
      'private default',
      'signature',
      'target',
      'initial',
    ]) {
      expect(rendered, isNot(contains(text)));
    }
    final submit = find.widgetWithText(FilledButton, 'Submit');
    expect(submit, findsNWidgets(2));
    expect(t.widgetList<FilledButton>(submit).every((w) => !w.enabled), isTrue);
    await t.tap(find.text('Submit').first);
    await t.pumpAndSettle();
    expect(host.selection, id);
    for (final (pane, slot) in [
      (0, 'label'),
      (1, 'express'),
      (0, scalarResultSlot),
    ]) {
      final key = '$id/$slot';
      await t.tap(_slot(pane, key));
      await t.pumpAndSettle();
      expect(host.selection, key);
      expect(model.inputAt(key), isNull);
      for (final i in [0, 1]) {
        final flags = t
            .getSemantics(_slot(i, key))
            .getSemanticsData()
            .flagsCollection;
        expect(flags.isSelected, Tristate.isTrue);
      }
    }
    expect(jsonEncode(model.draft), before);
    expect(model.members, isEmpty);
    expect(t.takeException(), isNull);
  });

  testWidgets(
    'Changing the signature and undoing it redraw the same form in both panes',
    (t) async {
      final host = _Host();
      final model = host.model;
      final id = model.sketchForm(_signature);
      await host.show(t);
      const revised = <String, dynamic>{
        'name': 'reserve',
        'path': 'other.py',
        'fields': [
          {
            'name': 'room',
            'kind': 'str',
            'choices': ['Desk', 'Bench'],
            'nullable': false,
            'initial': {'kind': 'required'},
          },
          {
            'name': 'express',
            'kind': 'bool',
            'nullable': false,
            'initial': {'kind': 'value', 'value': 'true'},
          },
        ],
      };
      void checkRevised() {
        expect(find.text('Result · float'), findsNothing);
        expect(find.text('reserve'), findsNWidgets(2));
        for (final form in t.widgetList<HugForm>(find.byType(HugForm))) {
          expect(form.inert, isTrue);
          expect(form.form['fields'], [
            {
              'name': 'room',
              'label': 'room',
              'kind': 'choice',
              'required': true,
              'choices': ['Desk', 'Bench'],
            },
            {
              'name': 'express',
              'label': 'express',
              'kind': 'bool',
              'required': false,
            },
          ]);
        }
        for (final i in [0, 1]) {
          expect(_slot(i, '$id/room'), findsOneWidget);
          expect(_slot(i, '$id/label'), findsNothing);
          expect(_slot(i, '$id/$scalarResultSlot'), findsNothing);
        }
      }

      host.redraw(() => expect(model.sketchForm(revised), id));
      await t.pumpAndSettle();
      checkRevised();
      host.redraw(() => model.step(redo: false));
      await t.pumpAndSettle();
      expect(find.text('Result · float'), findsNWidgets(2));
      expect(model.unbound?['signature'], _signature);
      host.redraw(() => model.step(redo: true));
      await t.pumpAndSettle();
      checkRevised();
      expect(t.takeException(), isNull);
    },
  );
}
