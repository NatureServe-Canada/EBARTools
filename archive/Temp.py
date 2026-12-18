import arcpy


if __name__ == '__main__':
    arcpy.MakeTableView_management("https://gis.natureserve.ca/arcgis/rest/services/NonNetworkData/NonNetworkData/MapServer/6", 'test_vw')
    