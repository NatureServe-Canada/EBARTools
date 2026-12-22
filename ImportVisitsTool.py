# encoding: utf-8

# Project: Ecosytem-based Automated Range Mapping (EBAR)
# Credits: Randal Greene, Christine Terwissen
# © NatureServe Canada 2026 under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)

# Program: ImportVisitsTool.py
# ArcGIS Python tool for importing visits into the EBAR geodatabase and relating them to the appropriate
# InputPoint/Line/Polygon based on SFID and Subnation

# Notes:
# - Normally called from EBAR Tools.pyt, unless doing interactive debugging
#   (see controlling process at the end of this file)


# import Python packages
import sys
import traceback
import arcpy
import io
import csv
import datetime
import locale
from decimal import Decimal
import EBARUtils
import TabularFieldMapping


class ImportVisitsTool:
    """Import point data into the InputDataset and InputPoint tables of the EBAR geodatabase"""
    def __init__(self):
        pass

    def runImportVisitsTool(self, parameters, messages):
        # check out any needed extension licenses
        #arcpy.CheckOutExtension('Spatial')

        # start time
        start_time = datetime.datetime.now()
        EBARUtils.displayMessage(messages, 'Start time: ' + str(start_time))

        # settings
        #arcpy.gp.overwriteOutput = True

        # make variables for parms
        EBARUtils.displayMessage(messages, 'Processing parameters')
        param_geodatabase = parameters[0].valueAsText
        param_raw_data_file = parameters[1].valueAsText
        param_subnation = parameters[2].valueAsText

        # use passed geodatabase as workspace (still seems to go to default geodatabase)
        arcpy.env.workspace = param_geodatabase

        # get table name prefix (needed for joined tables and feature classes in enterprise geodatabases)
        table_name_prefix = EBARUtils.getTableNamePrefix(param_geodatabase)

        # convert subnation to code
        if len(param_subnation) > 2:
            param_subnation = EBARUtils.getJurisidictionAbbreviation(param_geodatabase, param_subnation)
        
        # try to open data file as a csv
        infile = io.open(param_raw_data_file, 'r', encoding='utf-8-sig') #, encoding='mbcs') # mbcs encoding is Windows ANSI
        reader = csv.DictReader(infile)

        # process all file lines
        EBARUtils.displayMessage(messages, 'Processing file lines')
        count = 0
        sf_missings = 0
        duplicates = 0
        date_missings = 0
        id_missings = 0
        max_date_updates = 0
        min_date_updates = 0
        pending_date_updates = {
            '/InputPoint': {},
            '/InputLine': {},
            '/InputPolygon': {}
        }
        pending_visit_inserts = []
        pending_visit_lookup = {}
        pending_visit_updates = {}
        existing_visit_index = {}
        try:
            existing_visit_index = self.LoadVisitIndex(param_geodatabase, param_subnation)
            for file_line in reader:
                # check/add visit for current line
                sf_missing, duplicate, date_missing, id_missing, max_date_update, min_date_update = \
                    self.CheckAddVisit(param_geodatabase, file_line, param_subnation, pending_date_updates,
                                       pending_visit_inserts, pending_visit_lookup, pending_visit_updates,
                                       existing_visit_index)
                # increment/report counts
                count += 1
                if count % EBARUtils.batch_size == 0:
                    self.ApplyPendingDateUpdates(param_geodatabase, pending_date_updates)
                    self.ApplyPendingVisitChanges(param_geodatabase, pending_visit_inserts,
                                                  pending_visit_lookup, pending_visit_updates,
                                                  existing_visit_index)
                    EBARUtils.displayMessage(messages, 'Processed ' + str(count))
                if sf_missing:
                    sf_missings += 1
                if duplicate:
                    duplicates += 1
                if date_missing:
                    date_missings += 1
                if id_missing:
                    id_missings += 1
                if max_date_update:
                    max_date_updates += 1
                if min_date_update:
                    min_date_updates += 1
        except:
            # output error messages in exception so that summary of processing thus far gets displayed in finally
            EBARUtils.displayMessage(messages, '\nERROR processing file row ' + str(count + 1))
            tb = sys.exc_info()[2]
            tbinfo = ''
            for tbitem in traceback.format_tb(tb):
                tbinfo += tbitem
            pymsgs = 'Python ERROR:\nTraceback info:\n' + tbinfo + 'Error Info:\n' + str(sys.exc_info()[1])
            EBARUtils.displayMessage(messages, pymsgs)
            arcmsgs = 'ArcPy ERROR:\n' + arcpy.GetMessages(2)
            EBARUtils.displayMessage(messages, arcmsgs)
            EBARUtils.displayMessage(messages, '')
        finally:
            try:
                try:
                    self.ApplyPendingDateUpdates(param_geodatabase, pending_date_updates)
                finally:
                    self.ApplyPendingVisitChanges(param_geodatabase, pending_visit_inserts,
                                                  pending_visit_lookup, pending_visit_updates,
                                                  existing_visit_index)
            finally:
                try:
                    infile.close()
                finally:
                    # summary and end time
                    EBARUtils.displayMessage(messages, 'Summary:')
                    EBARUtils.displayMessage(messages, 'Processed - ' + str(count))
                    EBARUtils.displayMessage(messages, 'Missing SFID ignored - ' + str(sf_missings))
                    EBARUtils.displayMessage(messages, 'Duplicate ignored - ' + str(duplicates))
                    EBARUtils.displayMessage(messages, 'Imported without VisitDate - ' + str(date_missings))
                    EBARUtils.displayMessage(messages, 'Missing or unmatched SourceFeatureIDs - ' + str(id_missings))
                    EBARUtils.displayMessage(messages, 'InputPoint/Line/Polygon MaxDate updated - ' +
                                             str(max_date_updates))
                    EBARUtils.displayMessage(messages, 'InputPoint/Line/Polygon MinDate updated - ' +
                                             str(min_date_updates))
                    end_time = datetime.datetime.now()
                    EBARUtils.displayMessage(messages, 'End time: ' + str(end_time))
                    elapsed_time = end_time - start_time
                    EBARUtils.displayMessage(messages, 'Elapsed time: ' + str(elapsed_time))
        return

    def VisitIndexKey(self, sf_id, subnation):
        """Create a key that matches numeric SFIDs regardless of their string formatting."""
        return Decimal(str(sf_id)).normalize(), subnation

    def LoadVisitIndex(self, geodatabase, subnation):
        """Load visits for this subnation once so each input row avoids a Visit query."""
        visit_index = {}
        fields = ['SFID', 'Subnation', 'VisitDate', 'VisitNotes', 'VisitedBy', 'VisitID', 'InputPointID',
                  'InputLineID', 'InputPolygonID']
        where_clause = "Subnation = '" + subnation + "'"
        row = None
        with arcpy.da.SearchCursor(geodatabase + '/Visit', fields, where_clause) as cursor:
            for row in EBARUtils.searchCursor(cursor):
                if row['SFID'] is not None:
                    key = self.VisitIndexKey(row['SFID'], row['Subnation'])
                    visit = {
                        'SFID': row['SFID'],
                        'Subnation': row['Subnation'],
                        'VisitDate': row['VisitDate'],
                        'VisitNotes': row['VisitNotes'],
                        'VisitedBy': row['VisitedBy'],
                        'VisitID': row['VisitID'],
                        'InputPointID': row['InputPointID'],
                        'InputLineID': row['InputLineID'],
                        'InputPolygonID': row['InputPolygonID']
                    }
                    if key in visit_index:
                        visit_index[key].append(visit)
                    else:
                        visit_index[key] = [visit]
        if row:
            del row
        del cursor
        return visit_index

    def CheckAddVisit(self, geodatabase, file_line, subnation, pending_date_updates, pending_visit_inserts,
                      pending_visit_lookup, pending_visit_updates, existing_visit_index):
        """Add visit if it doesn't already exist and update related feature dates if needed"""

        # return flag defaults
        duplicate = False
        date_missing = False
        id_missing = True
        max_date_update = False
        min_date_update = False

        # read from file_line (fields must match exactly in input - no mapping mechanism)
        sf_id = file_line['source_feature_id']
        if not sf_id:
            return True, duplicate, date_missing, id_missing, max_date_update, min_date_update
        visit_date, partial = EBARUtils.extractDate(file_line['visit_date'])
        if not visit_date:
            date_missing = True
        visit_notes = file_line['visit_notes']
        visited_by = file_line['visited_by']
        detected = file_line['detected_ind']

        # check for duplicate visit
        pending_visit_match = None
        existing_visit_match = None
        if visit_notes:
            visit_notes = visit_notes.replace("'", '')
        if visited_by:
            visited_by = visited_by.replace("'", '')
        visit_index_key = self.VisitIndexKey(sf_id, subnation)
        if visit_index_key in existing_visit_index:
            for existing_visit in existing_visit_index[visit_index_key]:
                if visit_date and existing_visit['VisitDate'] != visit_date:
                    continue
                if visit_notes and existing_visit['VisitNotes'] != visit_notes:
                    continue
                if visited_by and existing_visit['VisitedBy'] != visited_by:
                    continue
                duplicate = True
                existing_visit_match = existing_visit
                visit_id = existing_visit['VisitID']
                visit_input_point_id = existing_visit['InputPointID']
                visit_input_line_id = existing_visit['InputLineID']
                visit_input_polygon_id = existing_visit['InputPolygonID']
        if not duplicate:
            pending_visit_key = visit_index_key
            if pending_visit_key in pending_visit_lookup:
                for pending_visit in pending_visit_lookup[pending_visit_key]:
                    if visit_date and pending_visit['visit_date'] != visit_date:
                        continue
                    if visit_notes and pending_visit['visit_notes'] != visit_notes:
                        continue
                    if visited_by and pending_visit['visited_by'] != visited_by:
                        continue
                    duplicate = True
                    pending_visit_match = pending_visit

        # check InputPoint/Line/Polygon with same sf_id and subnation for dates and get ID
        input_point_id = None
        input_line_id = None
        input_polygon_id = None
        for input_table in ('/InputPoint', '/InputLine', '/InputPolygon'):
            if input_table == '/InputPoint':
                id_field = 'InputPointID'
            elif input_table == '/InputLine':
                id_field = 'InputLineID'
            elif input_table == '/InputPolygon':
                id_field = 'InputPolygonID'
            table = geodatabase + input_table
            oid_field = arcpy.Describe(table).OIDFieldName
            row = None
            with arcpy.da.SearchCursor(table, [oid_field, 'MaxDate', 'MinDate', id_field],
                                       'SFID = ' + str(sf_id) + " AND Subnation = '" + subnation + "'") as cursor:
                for row in EBARUtils.searchCursor(cursor):
                    id_missing = False
                    # get ID
                    if input_table == '/InputPoint':
                        input_point_id = row[id_field]
                    elif input_table == '/InputLine':
                        input_line_id = row[id_field]
                    elif input_table == '/InputPolygon':
                        input_polygon_id = row[id_field]

                    if visit_date:
                        feature_id = row[id_field]
                        if feature_id in pending_date_updates[input_table]:
                            pending_update = pending_date_updates[input_table][feature_id]
                            max_date = pending_update[1]
                            min_date = pending_update[2]
                        else:
                            max_date = row['MaxDate']
                            min_date = row['MinDate']

                        original_max_date = max_date
                        original_min_date = min_date
                        # only update max_date if visit_date is greater
                        if not max_date or visit_date > max_date:
                            max_date_update = True
                            max_date = visit_date
                        # only update min_date if visit_date is less, and different than max_date
                        if not min_date or visit_date < min_date:
                            if visit_date < max_date:
                                min_date_update = True
                                min_date = visit_date
                        if max_date != original_max_date or min_date != original_min_date:
                            pending_date_updates[input_table][feature_id] = (
                                row[oid_field], max_date, min_date)
            if row:
                del row
            del cursor

        if not duplicate:
            pending_visit = {
                'values': [sf_id, subnation, visit_date, visit_notes, visited_by, detected,
                           input_point_id, input_line_id, input_polygon_id],
                'visit_date': visit_date,
                'visit_notes': visit_notes,
                'visited_by': visited_by
            }
            pending_visit_inserts.append(pending_visit)
            pending_visit_key = visit_index_key
            if pending_visit_key in pending_visit_lookup:
                pending_visit_lookup[pending_visit_key].append(pending_visit)
            else:
                pending_visit_lookup[pending_visit_key] = [pending_visit]
        elif pending_visit_match:
            # merge any newly found feature IDs into the pending Visit insert
            values = pending_visit_match['values']
            if input_point_id and (not values[6] or values[6] != input_point_id):
                values[6] = input_point_id
            if input_line_id and (not values[7] or values[7] != input_line_id):
                values[7] = input_line_id
            if input_polygon_id and (not values[8] or values[8] != input_polygon_id):
                values[8] = input_polygon_id
        else:
            # queue any changes to the existing Visit's feature IDs
            if visit_id in pending_visit_updates:
                updated_ids = list(pending_visit_updates[visit_id])
            else:
                updated_ids = [visit_input_point_id, visit_input_line_id, visit_input_polygon_id]
            updated = False
            if input_point_id and (not updated_ids[0] or updated_ids[0] != input_point_id):
                updated_ids[0] = input_point_id
                updated = True
            if input_line_id and (not updated_ids[1] or updated_ids[1] != input_line_id):
                updated_ids[1] = input_line_id
                updated = True
            if input_polygon_id and (not updated_ids[2] or updated_ids[2] != input_polygon_id):
                updated_ids[2] = input_polygon_id
                updated = True
            if updated:
                pending_visit_updates[visit_id] = updated_ids
                existing_visit_match['InputPointID'] = updated_ids[0]
                existing_visit_match['InputLineID'] = updated_ids[1]
                existing_visit_match['InputPolygonID'] = updated_ids[2]

        return False, duplicate, date_missing, id_missing, max_date_update, min_date_update

    def ApplyPendingDateUpdates(self, geodatabase, pending_date_updates):
        """Apply accumulated feature date changes using OID batches."""
        for input_table, id_field in (
                ('/InputPoint', 'InputPointID'),
                ('/InputLine', 'InputLineID'),
                ('/InputPolygon', 'InputPolygonID')):
            updates_by_id = pending_date_updates[input_table]
            if not updates_by_id:
                continue

            table = geodatabase + input_table
            oid_field = arcpy.Describe(table).OIDFieldName
            edit = arcpy.da.Editor(geodatabase, False)
            feature_ids = list(updates_by_id)
            for batch_start in range(0, len(feature_ids), EBARUtils.batch_size):
                batch_ids = feature_ids[batch_start:batch_start + EBARUtils.batch_size]
                batch_oids = [str(updates_by_id[feature_id][0]) for feature_id in batch_ids]
                batch_where_clause = oid_field + ' IN (' + ','.join(batch_oids) + ')'
                edit.startEditing(False, False)
                edit.startOperation()
                try:
                    row = None
                    with arcpy.da.UpdateCursor(table, [id_field, 'MaxDate', 'MinDate'],
                                               batch_where_clause) as cursor:
                        for row in EBARUtils.updateCursor(cursor):
                            feature_id = row[id_field]
                            update = updates_by_id[feature_id]
                            cursor.updateRow([feature_id, update[1], update[2]])
                    edit.stopOperation()
                    edit.stopEditing(True)
                    if row:
                        del row
                    del cursor
                    for feature_id in batch_ids:
                        del updates_by_id[feature_id]
                except Exception:
                    edit.stopOperation()
                    edit.stopEditing(False)
                    raise
            del edit

    def ApplyPendingVisitChanges(self, geodatabase, pending_visit_inserts, pending_visit_lookup,
                                 pending_visit_updates, existing_visit_index):
        """Insert new visits and update existing visit links in batches."""
        if not pending_visit_inserts and not pending_visit_updates:
            return

        visit_table = geodatabase + '/Visit'
        edit = arcpy.da.Editor(geodatabase, False)
        edit.startEditing(False, False)
        edit.startOperation()
        inserted_oids = []
        try:
            if pending_visit_inserts:
                insert_fields = ['SFID', 'Subnation', 'VisitDate', 'VisitNotes', 'VisitedBy', 'Detected',
                                 'InputPointId', 'InputLineID', 'InputPolygonID']
                with arcpy.da.InsertCursor(visit_table, insert_fields) as insert_cursor:
                    for pending_visit in pending_visit_inserts:
                        inserted_oid = insert_cursor.insertRow(pending_visit['values'])
                        if inserted_oid is None:
                            raise RuntimeError('InsertCursor did not return an ObjectID for a new Visit')
                        inserted_oids.append(inserted_oid)
                del insert_cursor

            if pending_visit_updates:
                visit_ids = list(pending_visit_updates)
                update_fields = ['VisitID', 'InputPointID', 'InputLineID', 'InputPolygonID']
                for batch_start in range(0, len(visit_ids), EBARUtils.batch_size):
                    batch_ids = visit_ids[batch_start:batch_start + EBARUtils.batch_size]
                    batch_where_clause = 'VisitID IN (' + ','.join([str(visit_id) for visit_id in batch_ids]) + ')'
                    row = None
                    with arcpy.da.UpdateCursor(visit_table, update_fields, batch_where_clause) as update_cursor:
                        for row in EBARUtils.updateCursor(update_cursor):
                            visit_id = row['VisitID']
                            update_cursor.updateRow([visit_id] + pending_visit_updates[visit_id])
                    if row:
                        del row
                    del update_cursor

            edit.stopOperation()
            edit.stopEditing(True)
            pending_visit_inserts[:] = []
            pending_visit_lookup.clear()
            pending_visit_updates.clear()
        except Exception:
            edit.stopOperation()
            edit.stopEditing(False)
            raise
        del edit

        if inserted_oids:
            oid_field = arcpy.Describe(visit_table).OIDFieldName
            oid_list = ','.join([str(oid) for oid in inserted_oids])
            where_clause = oid_field + ' IN (' + oid_list + ')'
            fields = ['SFID', 'Subnation', 'VisitDate', 'VisitNotes', 'VisitedBy', 'VisitID', 'InputPointID',
                      'InputLineID', 'InputPolygonID']
            row = None
            with arcpy.da.SearchCursor(visit_table, fields, where_clause) as cursor:
                for row in EBARUtils.searchCursor(cursor):
                    key = self.VisitIndexKey(row['SFID'], row['Subnation'])
                    visit = {
                        'SFID': row['SFID'],
                        'Subnation': row['Subnation'],
                        'VisitDate': row['VisitDate'],
                        'VisitNotes': row['VisitNotes'],
                        'VisitedBy': row['VisitedBy'],
                        'VisitID': row['VisitID'],
                        'InputPointID': row['InputPointID'],
                        'InputLineID': row['InputLineID'],
                        'InputPolygonID': row['InputPolygonID']
                    }
                    if key in existing_visit_index:
                        existing_visit_index[key].append(visit)
                    else:
                        existing_visit_index[key] = [visit]
            if row:
                del row
            del cursor


# controlling process
if __name__ == '__main__':
    iv = ImportVisitsTool()
    # hard code parameters for debugging
    param_geodatabase = arcpy.Parameter()
    param_geodatabase.value = 'D:/GIS/EBAR/EBARDevJan2026.gdb'
    param_raw_data_file = arcpy.Parameter()
    param_raw_data_file.value = 'C:/Users/rgree/OneDrive/EBAR_Sensitive_Material/CDN_CDC_Data/Saskatchewan/DataCut_2026/Visits/VisitsTest.csv'
    param_subnation = arcpy.Parameter()
    param_subnation.value = 'SK'
    parameters = [param_geodatabase, param_raw_data_file, param_subnation]
    iv.runImportVisitsTool(parameters, None)
