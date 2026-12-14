"""AFIX group inventory/editor. Never silently activates a different H model."""
import json
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QTableWidget,
  QTableWidgetItem,QFileDialog,QMessageBox,QHeaderView,QComboBox,QCheckBox)
from .riding_table import read_cif_inventory,afix_description,update_explicit_recipe
from .restraint_table import KINDS,read_restraints,row_status
from .disorder_priors import METRICS, apply_rows, prior_rows
from .disorder_job import digest


class RidingTab(QWidget):
    def __init__(self,cif_path,parent=None):
        super().__init__(parent);self.cif_path=cif_path;self.inventory=None;self.recipe=None;self.recipe_path=None
        layout=QVBoxLayout(self)
        note=QLabel('SHELXL AFIX mn: m defines geometry; n defines refinement. '
          'Read the loaded CIF (including embedded .res), then review/edit groups. '
          'This tab does not change the ordinary HAR “Ride on bonded parent” option. '
          'Apply writes a NEW explicit molecular-disorder recipe; native preflight is still required. '
          'Currently enabled: 13, 23, 33, 43, 93, 137, 147 (rotating O–H), 163. For 93, references are ordered: bonded heavy atom, '
          'then its plane-defining substituent. Other codes are retained for inspection, not substituted.')
        note.setWordWrap(True);layout.addWidget(note)
        buttons=QHBoxLayout();layout.addLayout(buttons)
        for text,slot in [('Read loaded CIF',self.reload_cif),('Load explicit recipe…',self.load_recipe),
                          ('Save table…',self.save_table),('Apply to new recipe…',self.save_recipe)]:
            button=QPushButton(text);button.clicked.connect(slot);buttons.addWidget(button)
        self.table=QTableWidget(0,8)
        self.table.setHorizontalHeaderLabels(['Use','Parent','Attached H labels','AFIX mn','Heavy references',
          'X–H (Å)','Uiso multiplier','Definition / status'])
        self.table.horizontalHeaderItem(4).setToolTip('AFIX33: bonded heavy X, then Y on the shortest other X bond. AFIX93: bonded heavy atom FIRST, then a substituent on that atom defining the plane. '
          'Other supported codes: explicit bonded heavy neighbours. Order and source images are preserved.')
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for column,width in enumerate((45,85,150,80,140,80,100,450)):self.table.setColumnWidth(column,width)
        self.table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.table.itemChanged.connect(self.update_status);layout.addWidget(self.table)
        group_controls=QHBoxLayout();layout.addLayout(group_controls)
        add_group=QPushButton('Add explicit riding group');add_group.clicked.connect(self.add_group)
        group_controls.addWidget(add_group)
        self.allow_new=QCheckBox('Allow new full-site groups in a general recipe')
        self.allow_new.setToolTip('Existing full-site coordinates and complete states are retained. New labels must match the recipe exactly. '
          'For a first riding definition, zero images mean the explicit unwrapped full-site positions as written. No nearest-bond or symmetry-image inference.')
        group_controls.addWidget(self.allow_new)
        note=QLabel('Distance targets and sigmas are in Å. '
          'SADI uses one sigma for all listed pairs. Other SHELXL cards retain their source text for review. '
          'Checked DFIX/DANG/SADI rows replace the distance list in a NEW explicit molecular-disorder recipe. '
          'New/imported pairs refer to the ASU coordinates, with zero image translations, NOT a nearest bond. '
          'Existing recipe images are preserved. Add explicit SIMU / Cartesian rigid-bond pairs or ISOR sites '
          'with blank Value and sigma in Å². Embedded ADP cards are inspection-only; DELU is not converted.')
        note.setWordWrap(True);layout.addWidget(note)
        self.restraints=QTableWidget(0,7)
        self.restraints.setHorizontalHeaderLabels(['Use','Restraint','Target (Å)','Sigma (Å or Å²)','Atom labels / consecutive pairs','Source instruction','Status'])
        self.restraints.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.restraints.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        for col,width in enumerate((45,175,165,165,240,230,400)):self.restraints.setColumnWidth(col,width)
        self.restraints.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.restraints.setMinimumHeight(160);layout.addWidget(self.restraints)
        rb=QHBoxLayout();layout.addLayout(rb)
        add=QPushButton('Add restraint');add.clicked.connect(lambda:self.display_restraints(self.restraint_rows()+[
            dict(kind='DFIX',value=None,sigma=.02,labels=[],source_text='',issues=[],origin='manual')]))
        remove=QPushButton('Remove selected restraints');remove.clicked.connect(self.remove_restraints)
        remove.setToolTip('Remove from the table only. Existing ADP priors in the recipe are preserved.')
        rb.addWidget(add);rb.addWidget(remove)
        self.status=QLabel('No CIF or explicit recipe loaded. No running job is modified.');self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def display(self,rows):
        self.table.blockSignals(True);self.table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            check=QTableWidgetItem();check.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Unchecked);check.setData(Qt.ItemDataRole.UserRole,row)
            if row.get('origin')=='embedded RES' and row.get('issues'):
                check.setFlags(Qt.ItemFlag.ItemIsSelectable)
                check.setToolTip('Unverified AFIX row. Review the CIF and use Add explicit riding group.')
            self.table.setItem(i,0,check)
            values=[row['parent'],' '.join(row['hydrogens']),str(row['afix']),' '.join(row['neighbors']),
              '' if row['bond_length_A'] is None else str(row['bond_length_A']),
              '' if row['Uiso_multiplier'] is None else str(row['Uiso_multiplier']),'']
            for j,value in enumerate(values,1):
                item=QTableWidgetItem(value)
                if j==7:item.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable)
                self.table.setItem(i,j,item)
        self.table.blockSignals(False)
        for i in range(len(rows)):self.row_status(i)

    def row_status(self,i):
        try:description=afix_description(int(self.table.item(i,3).text()))
        except ValueError:description='Invalid integer AFIX code'
        original=self.table.item(i,0).data(Qt.ItemDataRole.UserRole) or {}
        context=' '.join(filter(None,[original.get('origin'),
            f"RESI {original['residue']}" if original.get('residue') else '',
            f"PART {original['part']}" if original.get('part') is not None else '']))
        issues='; '.join(original.get('issues',[]))
        if issues and original.get('origin')=='embedded RES':
            issues='Inspection only: '+issues+'. Add an explicit riding group after review.'
        self.table.blockSignals(True)
        self.table.item(i,7).setText(' '.join(filter(None,[description,context,issues])))
        self.table.blockSignals(False)

    def update_status(self,item):
        self.row_status(item.row())
        self.status.setText('Edits are local to this table. No calculation has been changed or launched.')

    def rows(self,selected=False):
        output=[]
        for i in range(self.table.rowCount()):
            if selected and self.table.item(i,0).checkState()!=Qt.CheckState.Checked:continue
            old=dict(self.table.item(i,0).data(Qt.ItemDataRole.UserRole) or {})
            text=lambda j:self.table.item(i,j).text().strip()
            old.update(parent=text(1),hydrogens=text(2).replace(',',' ').split(),afix=int(text(3)),
              neighbors=text(4).replace(',',' ').split(),bond_length_A=float(text(5)) if text(5) else None,
              Uiso_multiplier=float(text(6)) if text(6) else None)
            afix_description(old['afix']);output.append(old)
        return output

    def error(self,exc):QMessageBox.warning(self,'Riding-H input',str(exc))

    def add_group(self):
        try:
            old=self.rows();chosen=[self.table.item(i,0).checkState() for i in range(self.table.rowCount())]
            old.append(dict(parent='',hydrogens=[],afix=0,neighbors=[],bond_length_A=None,Uiso_multiplier=None,
                            origin='manual explicit full-site group',issues=['Choose geometry, identities, length and Uiso link']))
            self.display(old)
            for i,state in enumerate(chosen):self.table.item(i,0).setCheckState(state)
            self.status.setText('New row is unchecked. Review explicit full-site identities; no atom or configuration was added.')
        except (ValueError,KeyError,TypeError) as exc:self.error(exc)

    def display_restraints(self,rows):
        self.restraints.setRowCount(len(rows))
        for i,row in enumerate(rows):
            check=QTableWidgetItem();check.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Checked if row.get('selected') else Qt.CheckState.Unchecked)
            if row.get('issues'):
                check.setCheckState(Qt.CheckState.Unchecked)
                check.setFlags(Qt.ItemFlag.ItemIsSelectable)
                check.setToolTip('Inspection only. Use Add restraint for an explicit supported row.')
            self.restraints.setItem(i,0,check)
            kind=QComboBox();kind.addItems(KINDS);kind.setCurrentText(row['kind']);self.restraints.setCellWidget(i,1,kind)
            values=['' if row.get('value') is None else str(row['value']),
                '' if row.get('sigma') is None else str(row['sigma']),' '.join(row.get('labels',[])),
                row.get('source_text',''),row_status(row)]
            for j,value in enumerate(values,2):
                item=QTableWidgetItem(value)
                if j>=5:item.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable)
                self.restraints.setItem(i,j,item)
            self.restraints.item(i,5).setData(Qt.ItemDataRole.UserRole,dict(row))
            if row.get('native_prior') or row.get('native_group') or row.get('issues'):
                kind.setEnabled(False)
            if row.get('native_prior'):
                self.restraints.item(i,4).setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsSelectable)
            kind.currentTextChanged.connect(self.change_metric)

    def change_metric(self, text):
        widget=self.sender()
        for i in range(self.restraints.rowCount()):
            if self.restraints.cellWidget(i,1) is not widget:continue
            table=self.restraints
            table.item(i,0).setCheckState(Qt.CheckState.Unchecked)
            # Never reuse a distance or its default sigma as a variance sigma.
            for j in (2,3):table.item(i,j).setText('')
            meta=table.item(i,5).data(Qt.ItemDataRole.UserRole)
            if text=='DANG' and meta.get('origin')=='manual':
                table.item(i,3).setText('0.04')
            table.item(i,6).setText(row_status(dict(meta,kind=text)))
            self.status.setText('Check labels and enter sigma in '+('Å² for ADPs.' if text in METRICS else 'Å for distances.'))
            return

    def restraint_rows(self,selected=False):
        rows=[]
        for i in range(self.restraints.rowCount()):
            chosen=self.restraints.item(i,0).checkState()==Qt.CheckState.Checked
            if selected and not chosen:continue
            row=dict(self.restraints.item(i,5).data(Qt.ItemDataRole.UserRole) or {})
            text=lambda j:self.restraints.item(i,j).text().strip()
            row.update(kind=self.restraints.cellWidget(i,1).currentText(),value=text(2) or None,sigma=text(3) or None,
                       labels=text(4).replace(',',' ').split(),selected=chosen,activation='not_applied_until_new_recipe_saved')
            rows.append(row)
        return rows

    def remove_restraints(self):
        for i in sorted({v.row() for v in self.restraints.selectedIndexes()},reverse=True):self.restraints.removeRow(i)

    def reload_cif(self):
        try:
            if (self.table.rowCount() or self.restraints.rowCount()) and QMessageBox.question(self,'Replace table?',
                'Discard unsaved table edits and reread the loaded CIF?')!=QMessageBox.StandardButton.Yes:return
            path=self.cif_path()
            inventory=read_cif_inventory(path)
            restraints=read_restraints(path)
            if digest(Path(path))!=inventory['source_sha256']:
                raise ValueError('CIF changed during import; reload it')
            self.inventory=inventory;self.display(inventory['rows'])
            self.display_restraints(restraints)
            self.status.setText(f"{len(self.inventory['rows'])} H-bearing groups. "+' '.join(self.inventory['warnings'])+
              ' Original CIF unchanged; inferred connectivity is only a suggestion.')
        except (OSError,ValueError,RuntimeError) as exc:self.error(exc)

    def load_recipe(self):
        path,_=QFileDialog.getOpenFileName(self,'Load existing explicit disorder recipe','','JSON (*.json)')
        if not path:return
        try:
            raw=Path(path).read_bytes()
            recipe=json.loads(raw);riding=recipe.get('fit_options',{}).get('riding',{})
            if 'fit_options' not in recipe:raise ValueError('Expected an explicit molecular-disorder preparation recipe')
            if riding and riding.get('model')!='geometry_response':raise ValueError('Existing riding groups must use geometry_response')
            rows=[dict(parent=g['parent'],hydrogens=g['hydrogens'],afix=10*g['geometry']+g['mode'],neighbors=g['neighbors'],
              bond_length_A=g['bond_length_A'],Uiso_multiplier=g['Uiso_multiplier'],origin='explicit recipe',issues=[])
              for g in riding.get('groups',[])]
            if self.table.rowCount():
                if QMessageBox.question(self,'Merge explicit groups?',
                    'Keep the table edits and fill missing lengths, neighbours and Uiso links from matching explicit recipe groups?')!=QMessageBox.StandardButton.Yes:return
                existing=self.rows()
                for row in rows:
                    found=[r for r in existing if r['parent']==row['parent'] and set(r['hydrogens'])==set(row['hydrogens'])]
                    if len(found)==1:
                        for key in ('neighbors','bond_length_A','Uiso_multiplier'):
                            if not found[0][key]:found[0][key]=row[key]
                        if found[0]['afix']==0:found[0]['afix']=row['afix']
                    elif not found:existing.append(row)
                rows=existing
            adps=list(prior_rows(recipe))
            self.recipe=recipe;self.recipe_path=Path(path).resolve();self.recipe_bytes=raw
            self.display(rows);self.allow_new.setChecked(False)
            distance=recipe['fit_options'].get('distance_restraints',[])
            existing=[r for r in self.restraint_rows() if not r.get('native_prior') and not r.get('native_group')]
            if distance:
                for group in distance:
                    existing.append(dict(kind=group['kind'],value=group.get('target_A'),sigma=group['sigma_A'],
                        labels=[s for p in group['pairs'] for s in p['labels']],native_group=group,
                        source_text='Explicit recipe (images retained)',issues=[],origin='explicit recipe'))
            self.display_restraints(existing+adps)
            self.status.setText('Recipe loaded. Select rows to update. Existing state memberships and images are preserved.')
        except (OSError,ValueError,KeyError,TypeError) as exc:self.error(exc)

    def save_table(self):
        path,_=QFileDialog.getSaveFileName(self,'Save a NEW AFIX inventory','','JSON (*.json)')
        if not path:return
        try:
            data=dict(self.inventory or {},schema='lamagoet_afix_restraint_inventory_v2',rows=self.rows(),
                      restraints=self.restraint_rows(),ordinary_HAR_changed=False)
            with Path(path).open('x') as f:json.dump(data,f,indent=2,allow_nan=False);f.write('\n')
            self.status.setText('Inventory saved; this is not a refinement input or a convergence result.')
        except (OSError,ValueError) as exc:self.error(exc)

    def save_recipe(self):
        try:
            if self.recipe is None:raise ValueError('Load an explicit molecular-disorder recipe first')
            rows=self.rows(selected=True)
            selected=self.restraint_rows(selected=True)
            if not rows and not selected:raise ValueError('Select at least one AFIX group or supported restraint using Use')
            self.check_sources(rows,selected)
            result=update_explicit_recipe(self.recipe,rows,allow_new=self.allow_new.isChecked()) if rows else self.recipe
            if selected:
                import gemmi
                source_cif=(self.recipe_path.parent/self.recipe['input_cif']).resolve()
                blocks=[b for b in gemmi.cif.read_file(str(source_cif)) if b.find_values('_atom_site_label')]
                if len(blocks)!=1:raise ValueError('One original ASU CIF block required')
                result=apply_rows(result,selected,[gemmi.cif.as_string(t) for t in blocks[0].find_values('_atom_site_label')])
            path,_=QFileDialog.getSaveFileName(self,'Write a NEW explicit disorder recipe','','JSON (*.json)')
            if not path:return
            # Moving a recipe must not change the meaning of its input paths.
            self.check_sources(rows,selected)
            for key in ('input_cif','observations'):
                result[key]=str((self.recipe_path.parent/result[key]).resolve())
            with Path(path).open('x') as f:json.dump(result,f,indent=2,allow_nan=False);f.write('\n')
            self.status.setText('New recipe written. Open Experimental molecular disorder → Prepare inputs for native preflight. No job launched.')
        except (OSError,ValueError,KeyError,TypeError) as exc:self.error(exc)

    def check_sources(self,rows,selected):
        if hasattr(self,'recipe_bytes') and self.recipe_path.read_bytes()!=self.recipe_bytes:
            raise ValueError('Source recipe changed; load it again before applying edits')
        if any(r.get('origin') in ('embedded RES','CIF distance suggestion') for r in rows+selected):
            source=(self.recipe_path.parent/self.recipe['input_cif']).resolve()
            if not self.inventory or digest(source)!=self.inventory['source_sha256']:
                raise ValueError('Imported rows require the same CIF as the recipe. Reload the matching CIF or add explicit rows.')
