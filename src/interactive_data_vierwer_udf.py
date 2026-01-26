import datetime
import os
import pickle
import pandas as pd
import sqlite3
from typing import Annotated
import xlwings as xw

import filter_utils
import transformation_utils
import helpers

file_cache = {}
table_cache = {}

DfNoIndex = Annotated[pd.DataFrame, {"index": False}]
DfNoHeader = Annotated[pd.DataFrame, {"index": False,"header":False}]

FILE_OPTIONS = [ ('File Name', None, 'Name of file to be read. Can be absolute path or just base file name.'),
                 ('Directory', None, 'Directory that holds the data file (File Name should hold base file name)'),
                 ('Cache Instruction',None,'Use Reload if file should be re-read or Clear if file contents should be cleared from cache to free up memory'),
                 ('Table Name',None,'Name of the table to return if data file is SQLite'),
                 ('SQL',None,'SQL to be used to retreive data if data file is SQLite'),
                 ('Attribute',None,'Can be either table name if data file is SQLite or name of Python object attribute if data file is pickle')]

FILE_EXTENSION_PD_FUNCTION_MAP = { 'parquet':pd.read_parquet,
                                   'pdpickle':pd.read_pickle,
                                   'xlsx':pd.read_excel,
                                   'xls':pd.read_excel,
                                   'csv':pd.read_csv,
                                   'pickle':None,
                                   'db':None  }


def read_sqlite_data(file_name:str,cache_instruction:str,file_info:object) -> pd.DataFrame:
    attribute = helpers.coalesce(file_info.attribute,file_info.table_name)
    if attribute is not None:
        sql = f"SELECT * FROM {attribute}"
        cache_key = (file_name,attribute)
    elif file_info.sql is not None:
        sql = file_info.sql
        cache_key = (file_name,file_info.sql)
    else:
        sql = "SELECT * FROM sqlite_master WHERE type == 'table'"
        cache_key = (file_name,'<master>')

    df = None
    if cache_instruction == 'clear':
        if file_name in file_cache:
            del file_cache[cache_key]
        df = pd.DataFrame({'Message':['Cache entry cleared'],'Cache Entry':[cache_key]})
    elif cache_instruction != 'reload':
        df = file_cache.get(cache_key)

    if df is None:
        conn = sqlite3.connect(file_name)
        df = pd.read_sql_query(sql,conn)
        if cache_key[1] == '<master>':
            row_count_list = []
            for table_name in df.name:
                row_count_list.append(pd.read_sql_query(f'SELECT COUNT(*) FROM {table_name}',conn).iloc[0][0])
            
            df.insert(2,'row_count',row_count_list)
                
        file_cache[cache_key] = df
    
    return df.copy()
    
    
def read_file(file_info_df):
    file_info = helpers.get_options_info(file_info_df, FILE_OPTIONS)
    file_name = file_info.file_name
    if file_name is None:
        raise Exception('Please specify a file name')
    cache_instruction = helpers.coalesce(file_info.cache_instruction,'').lower()
    directory = helpers.coalesce(file_info.directory,os.path.join(os.environ.get('temp')))

    if os.path.basename(file_name) == file_name:
        file_name = os.path.join(directory,file_name)
        
    if file_name.find('.') == -1:
        for extension in FILE_EXTENSION_PD_FUNCTION_MAP.keys():
            if os.path.isfile(file_name + '.' + extension):
                file_name +=  '.' + extension
                break
        
    if not os.path.isfile(file_name):
        raise Exception(f'Could not find file: {file_name}')
    
    if file_name.endswith('.db'):
        return read_sqlite_data(file_name, cache_instruction, file_info)
        
    if cache_instruction == 'clear':
        if file_name in file_cache:
            del file_cache[file_name]
            df = pd.DataFrame({'Message':['Cache entry cleared'],'Cache Entry':[file_name]})
    else:
        file_contents = file_cache.get(file_name)
        if file_contents is not None:
            return file_contents.copy()

    if file_name.endswith('.pickle'):
        if file_contents is None:
            with open(file_name,'rb') as f:
                data_obj = pickle.load(f)
        else:
            data_obj = file_contents
    
        if type(data_obj) == pd.DataFrame:
            df = data_obj
        else:
            if not pd.isnull(file_info.attribute):
                df = getattr(data_obj,file_info.attribute)
            else:
                attributes = [attr for attr in dir(data_obj) if not attr.startswith('__')]
                types = [ str(type(getattr(data_obj,a))) for a in attributes ]
                shapes = [ str(getattr(data_obj,a).shape) if types[i] == "<class 'pandas.core.frame.DataFrame'>"  else None for i,a in enumerate(attributes) ]
                df = pd.DataFrame({'Attribute':attributes,'Type':types,'Shape':shapes})
    else:
        file_extension = os.path.splitext(file_name)[1][1:]
        pd_read_function = FILE_EXTENSION_PD_FUNCTION_MAP.get(file_extension.lower())
        df = pd_read_function(file_name)

    file_cache[file_name] = df
    
    return df.copy()


@xw.func
def IDVListFileColums(FileInfo:DfNoHeader,MatchString=None) -> DfNoIndex:
    try:
        data_df = read_file(FileInfo)
        has_error = False
    except Exception as e:
        data_df =  pd.DataFrame({'#Error': [  str(e) ]})
        has_error = True

    if not has_error:
        columns = [ x for x in list(data_df) if not str(x).startswith('Unnamed:') ]
        if MatchString is not None:
            columns = [ x for x in columns if x.lower().find(MatchString.lower()) != -1 ]
        
        data_df = pd.DataFrame({'Column Name':sorted(columns)})

    return data_df


@xw.func
def IDVTableFromFile(FileInfo:DfNoHeader,FilterParameters: DfNoHeader=None,TransformationParameters:DfNoHeader=None) -> DfNoIndex:
    transformation_options = None
    try:
        data_df = read_file(FileInfo)

        data_df.columns = [ str(x) for x in data_df ] 

        if FilterParameters is not None:
            query_params = filter_utils.get_query_params(FilterParameters.values.tolist())
            data_df = filter_utils.filter_query_params(query_params,data_df)
    
        now = datetime.datetime.now()
        first_cell = 'Updated At: %s' % now.strftime('%Y-%m-%d %H:%M:%S')
        if TransformationParameters is not None:
            transformation_options = helpers.get_options_info(TransformationParameters,transformation_utils.TRANSFORMATION_OPTIONS,
                                                              repeatable_options=transformation_utils.REPEATABLE_OPTIONS)
            data_df = transformation_utils.get_transformed_data(transformation_options, data_df, table_cache, FilterParameters)
            if transformation_options.reference_name:
                #first_cell = '%s|Updated At %s' % (transformation_options.reference_name,datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                table_cache[transformation_options.reference_name] = data_df.copy()
    
        first_row = [first_cell]
        first_row += [ None ] * (len(data_df.columns) - len(first_row))
        data_df.columns = pd.MultiIndex.from_tuples(zip(first_row,data_df.columns))
    except Exception as e:
        import traceback
        traceback.print_exc()
        data_df =  pd.DataFrame({'#Error:'+datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'): [  str(e) ]})

    return data_df


range_call_dict = {}

@xw.func
def IDVPTableFromRange(Range:xw.Range,FilterParameters: DfNoHeader=None,TransformationParameters:DfNoHeader=None) -> DfNoIndex:
    transformation_options = None
    try:
        range_address = Range.get_address(include_sheetname=True)
        # Added cache logic to prevent endless loops
        data_df,cache_time = range_call_dict.get(range_address,(None,None))
        
        is_cache_stale = cache_time is not None and (datetime.datetime.now() - cache_time).seconds > 3
        if data_df is None or is_cache_stale:
            wb = xw.Book.caller()
            if str(Range.value) == 'Updated At' or str(Range.value).find('|Updated at') != -1:
                sheet_name = range_address.split('!')[0]
                #col_letter = convert_to_column_letter(Range.column)
                #range = wb.sheets[sheet_name].range('%s%d' % (col_letter,Range.row+1)).expand()
                rng = wb.sheets[sheet_name].range("H4").expand()
            else:
                rng = Range.expand()
                rng = wb.sheets[range_address.split('!')[0]].range(range_address.split('!')[1]).expand()
            
            data_df = rng.options(pd.DataFrame, 
                                  header=1,
                                  index=False, 
                                  expand='table').value
            range_call_dict[range_address] = (data_df,datetime.datetime.now()) 
        elif data_df is not None:
            del range_call_dict[range_address]
            
        if FilterParameters is not None:
            query_params = filter_utils.get_query_params(FilterParameters.values.tolist())
            data_df = filter_utils.filter_query_params(query_params,data_df)
    
        now = datetime.datetime.now()
        first_cell = 'Updated At %s' % now.strftime('%Y-%m-%d %H:%M:%S')
        if TransformationParameters is not None:
            transformation_options = helpers.get_options_info(TransformationParameters,transformation_utils.TRANSFORMATION_OPTIONS,
                                                              repeatable_options=transformation_utils.REPEATABLE_OPTIONS)
            data_df = transformation_utils.get_transformed_data(transformation_options, data_df, table_cache, FilterParameters)
            if transformation_options.reference_name:
                first_cell = '%s|Updated At %s' % (transformation_options.reference_name,datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                table_cache[transformation_options.reference_name] = data_df.copy()
    
        first_row = [first_cell,str(datetime.datetime.now())] 
        first_row += [ None ] * (len(data_df.columns) - len(first_row))
        data_df.columns = pd.MultiIndex.from_tuples(zip(first_row,data_df.columns))
    except Exception as e:
        import traceback
        traceback.print_exc()
        data_df =  pd.DataFrame({'#Error:'+datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'): [  str(e) ]})

    return data_df


@xw.func
def IDVListTransformationParameters() -> DfNoIndex:
    df = pd.DataFrame(transformation_utils.TRANSFORMATION_OPTIONS,columns=['Parameter','Default Value','Description'])
    default_values = [ None if x is None else None if type(x) == list else 'Y' if x == True else 'N' if x == False else x for x in df['Default Value'] ]
    df['Default Value'] = default_values
    
    return df


@xw.func
def IDVListDataFileParameters() -> DfNoIndex:
    df = pd.DataFrame(FILE_OPTIONS,columns=['Parameter','Default Value','Description'])
    default_values = [ None if x is None else None if type(x) == list else 'Y' if x is True else 'N' if x is False else x for x in df['Default Value'] ]
    df['Default Value'] = default_values
    
    return df

@xw.func
def IDVListAggregationFunctions() -> DfNoIndex:
    names,descriptions = zip(*sorted(transformation_utils.AGGREGATION_FUNCTIONS.items()))
    return pd.DataFrame({'Name':names,'Description':descriptions})


if __name__ == '__main__':
    xw.serve()