# encoding: utf-8

# Project: Ecosytem-based Automated Range Mapping (EBAR)
# Credits: Randal Greene, Christine Terwissen
# © NatureServe Canada 2026 under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)

# Program: AddSynonymsTool.py
# ArcGIS Python tool for adding BIOTICS Synonyms not already in the Species or Synonym tables

# Notes:
# - Normally called from EBAR Tools.pyt, unless doing interactive debugging
#   (see controlling process at the end of this file)


# import Python packages
import arcpy
import io
import csv
import EBARUtils


class AddSynonymsTool:
    """Add BIOTICS Synonyms not already in the Species or Synonym tables"""
    def __init__(self):
        pass

    def runAddSynonymsTool(self, parameters, messages):
        # make variables for parms
        param_geodatabase = parameters[0].valueAsText
        param_csvs = parameters[1].valueAsText
        param_csvs = param_csvs.replace("'", '')
        param_csvs = param_csvs.split(';')

        for param_csv in param_csvs:
            EBARUtils.displayMessage(messages, 'File: ' + param_csv)
            # try to open data file as a csv
            infile = io.open(param_csv, 'r', encoding='utf-8-sig') #encoding='mbcs') # mbcs encoding is Windows ANSI
            reader = csv.DictReader(infile)

            # read existing Names into lists
            EBARUtils.displayMessage(messages, 'Reading existing Scientific Names')
            species_dict = EBARUtils.readSpecies(param_geodatabase)
            synonym_dict = EBARUtils.readSynonyms(param_geodatabase)
            element_species_dict = EBARUtils.readElementSpecies(param_geodatabase)

            # process all file lines
            EBARUtils.displayMessage(messages, 'Processing file lines')
            count = 0
            added = 0
            skipped = 0
            for file_line in reader:
                scientific_name = file_line['scientific_name']
                if scientific_name.lower() in species_dict:
                    EBARUtils.displayMessage(messages, 'WARNING: ' + scientific_name + ' already has ' +
                                             'BIOTICS_ELEMENT_NATIONAL record with SpeciesID ' +
                                             str(species_dict[scientific_name.lower()]))
                    skipped += 1
                elif scientific_name.lower() in synonym_dict:
                    EBARUtils.displayMessage(messages, 'WARNING: ' + scientific_name + ' already has Synonym record ' +
                                             'with SynonymID ' + str(synonym_dict[scientific_name.lower()]))
                    skipped += 1
                else:
                    # check element_national_id
                    element_national_id = int(float(file_line['element_national_id']))
                    if element_national_id not in element_species_dict:
                        EBARUtils.displayMessage(messages,
                                                 'WARNING: ' + str(element_national_id) +
                                                 ' does not have Species record')
                    else:
                        # add
                        short_citation_author = None
                        if len(file_line['short_citation_author']) > 0:
                            short_citation_author = file_line['short_citation_author']
                        short_citation_year = None
                        if len(file_line['short_citation_year']) > 0:
                            short_citation_year = file_line['short_citation_year']
                        formatted_full_citation = None
                        if len(file_line['formatted_full_citation']) > 0:
                            formatted_full_citation = file_line['formatted_full_citation']
                        author_name = None
                        if len(file_line['author_name']) > 0:
                            author_name = file_line['author_name']
                        n_synonym_note = None
                        if len(file_line['n_synonym_note']) > 0:
                            n_synonym_note = file_line['n_synonym_note']
                        insert_cursor = arcpy.da.InsertCursor(param_geodatabase + '/Synonym',
                                                              ['SpeciesID', 'SynonymName', 'SHORT_CITATION_AUTHOR',
                                                               'SHORT_CITATION_YEAR', 'FORMATTED_FULL_CITATION',
                                                               'AUTHOR_NAME', 'N_SYNONYM_NOTE'])
                        insert_cursor.insertRow([element_species_dict[element_national_id], scientific_name,
                                                short_citation_author, short_citation_year, formatted_full_citation,
                                                author_name, n_synonym_note])
                        del insert_cursor
                        added += 1
                count += 1

            # summary and end time
            EBARUtils.displayMessage(messages, 'Summary:')
            EBARUtils.displayMessage(messages, 'Processed - ' + str(count))
            EBARUtils.displayMessage(messages, 'Added - ' + str(added))
            EBARUtils.displayMessage(messages, 'Skipped - ' + str(skipped))

            infile.close()

        return


# controlling process
if __name__ == '__main__':
    ast = AddSynonymsTool()
    # hard code parameters for debugging
    param_geodatabase = arcpy.Parameter()
    param_geodatabase.value = 'D:/GIS/EBAR/EBAR4.gdb'
    param_csvs = arcpy.Parameter()
    param_csvs.value = "'C:/Users/rgree/Downloads/synonyms_test.csv'"
    parameters = [param_geodatabase, param_csvs]
    ast.runAddSynonymsTool(parameters, None)
