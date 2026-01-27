# Standard imports
import numpy as np
import numbers
import pandas as pd
import pandas.api.types
import re

# Local imports
import filter_utils
import pandas_custom_aggregation_functions

TRANSFORMATION_OPTIONS = [ ('Aggregation Type', None,'Specify how data should be aggregetated. Opetions: GroupBy, Matrix, Matrix%'),
                           ('Aggregation Columns', [],'Which columns should be aggregated, default operation is sum. Use |<agg function> to use different aggregation operation'),
                           ('Drop Zero Rows', False,'Drop the row if all numerical values are 0'),
                           ('Include Totals Column', False,'Add a column with the sum of all numerical columns for each row'),
                           ('Include Totals Row', False,'Add a row with the sum of all numerical columns'),
                           ('Display Columns', [],'Comma separated list of columns to be included in the result set. Use |<new name> to change column name'),
                           ('Rename Column', [],'Rename a column in the table. Usuage: <old name>=<new name>. May be repeated to rename multiple columns'),
                           ('Drop Columns', [],'Comma separated list of columns to be dropped from the result set'),
                           ('Matrix Column', None,'Column to be used as columns if aggregation type is Matrix or Matrix%'),
                           ('Matrix Row', [],'Column to be used as row if aggregation type is Matrix or Matrix%'),
                           ('Matrix Sort Column',None,'Column to be used for sorting rows in matrix'),
                           ('Matrix Sort Row', None,'Column to be used for sorting columns in matrix'),
                           ('Reference Name', None,'Asssign reference name in result set to be used in merging multiple tables'),
                           ('Pre Derived Column', None,'Create a derived column using Python logic that can be used in aggregations'),
                           ('Derived Column', None,'Create a derived column using Python logic (post aggregations)'),
                           ('Group By Columns',[],'Columns to group by if the aggregation type is GroupBy'),
                           ('Sort By',[],'Columns to sort by. Default is ascending. Add |desc to each column if the order should be descending'),
                           ('Top',None,'Show top X rows'),
                           ('Post Mask',None,'Apply pandas filter mask post aggregations to select rows'),
                           ('Post Query',None,'Apply pandas query post aggregations to select rows'),
                           ('Transpose',False,'Transpose result set (Y or N)')]


REPEATABLE_OPTIONS = ['Derived Column','Pre Derived Column','Derived Row','Post Mask','Post Query','Rename Columns']

AGGREGATION_FUNCTIONS = { 'count': 'Number of non-null observations',
                          'first': 'Return the last record of the group',
                          'last': 'Return the first record of the group',
                          'mad': 'Mean absolute deviation',
                          'max': 'Maximum',
                          'mean': 'Mean of values',
                          'median': 'Arithmetic median of values',
                          'min': 'Minimum',
                          'nunique': 'Number of unique non-null observations',
                          'prod': 'Product of values',
                          'quantile': 'Sample quantile (value at 50%)',
                          'sem': 'Unbiased standard error of the mean',
                          'skew': 'Unbiased skewness (3rd moment)',
                          'std': 'Unbiased standard deviation',
                          'sum': 'Sum of values',
                          'totret': 'Total return of a series: PROD(r+1) - 1',
                          'var': 'Unbiased variance' }

CUSTOM_AGG_FUNCTIONS = {'csv':pandas_custom_aggregation_functions.comma_separated_values,
                        'totret':pandas_custom_aggregation_functions.total_return }

def extract_columns_from_formula(formula):
    idx = 0
    column_list = []
    pattern = re.compile('\W')
    while True:
        idx = formula.find('data.',idx)
        if idx == -1:
            break
        if formula[idx+5] == '[':
            end_idx = formula.find(']',idx+5)
            column_list.append(formula[idx+6:end_idx].strip(" \"'"))
        else:
            match = pattern.search(formula,idx+5)
            end_idx = len(formula) if match is None else match.start(0)
            column_name = formula[idx+5:end_idx].strip(" \"'")
            if column_name != 'groupby' and not formula[idx+5:].startswith('apply('):
                column_list.append(formula[idx+5:end_idx].strip(" \"'"))
        idx = end_idx+1 
        if idx >= len(formula):
            break
    
    return column_list


def add_derived_column(column_names,formula,df):
    if df.empty or not column_names:
        return
    formula_elements = formula.split(';')
    formula = formula_elements[0]
    
    formula_columns = extract_columns_from_formula(formula)
    missing_columns = [ x for x in formula_columns if x not in list(df) ]
    
    if missing_columns:
        raise Exception(f"The following columns used in the derived column formula are missing from the data: {', '.join(missing_columns)}")
        
    for formula_column in formula_columns:
        if pandas.api.types.is_numeric_dtype(df[formula_column]):
            df[formula_column].fillna(0,inplace=True)
        elif df[formula_column].dtype != np.dtype('datetime64[ns]'):
            try:
                df[formula_column] = pd.to_numeric(df[formula_column]).fillna(0)
            except:
                pass
    
    values = eval(formula)

    loc = None
    mask = None
    if len(formula_elements) > 1:
        for element in formula_elements[1:]:
            if element.startswith('filter:'):
                mask_formula = element.split(':')[1]
                mask = eval(mask_formula)
            else:
                for column_name in column_names.split(","):
                    if column_name in list(df):
                        continue
                    before_or_after,col_name = element.split(':')
                    if before_or_after.lower() not in ('before','after'):
                        raise Exception('Please specify before or after for derived column: %s' % column_name)
                    if col_name not in df:
                        col_name = eval(col_name) #Could be something other than a string
                    loc = list(df).index(col_name)
                    if before_or_after.lower() == 'after':
                        loc = loc + 1
                    df.insert(loc,column_name,None)

    for column_name in column_names.split(","):
        if mask is not None:
            if type(values) == pd.Series:
                values = values[mask]
                
            df.loc[mask,column_name] = values
        else:
            df[column_name] = values


def add_derived_columns(data_df,derived_columns):
    derived_column_names = set()
    new_columns = []

    if data_df.empty:
        return derived_column_names,new_columns

    for derived_column in derived_columns:
        if derived_column is None:
            continue
        idx = derived_column.find('=')
        formula = derived_column[idx+1:]
        column_names = derived_column[:idx].strip()
        derived_column_names.update(column_names.split(","))
        new_columns.extend([ x for x in column_names.split(",") if x not in data_df ])
        
        add_derived_column(column_names,formula,data_df)
    
    return derived_column_names,new_columns


def get_matrix_data(transformation_options,data_df,client_cache):
    if transformation_options.matrix_column not in data_df:
        raise Exception('Please specify valid matrix columns')
    missing_row_cols = [ x for x in transformation_options.matrix_row if x not in data_df ]
    if missing_row_cols:
        raise Exception('Please specify valid matrix rows: %s' % ','.join(missing_row_cols))
    data_df[transformation_options.matrix_column] = \
         data_df[transformation_options.matrix_column].fillna('Unclassified').replace('','Unclassified')
    data_df[transformation_options.matrix_row] = \
         data_df[transformation_options.matrix_row].fillna('Unclassified').replace('','Unclassified')
    elements = transformation_options.aggregation_columns[0].split('|')
    aggr_column = elements[0]
    aggfunc = np.sum if len(elements)<2 else CUSTOM_AGG_FUNCTIONS.get(elements[1],elements[1])
    display_data_df =  data_df.pivot_table(index=transformation_options.matrix_row,
                                           columns=transformation_options.matrix_column,
                                           values=aggr_column,aggfunc=aggfunc).sort_index(axis=1).sort_index(axis=0)
    # Drop rows for which all columns are 0. Always do this for 'Other' rows or do so for all rows if explicitly requested.
    if transformation_options.aggregation_type.lower() == 'matrix%':
        display_data_df = display_data_df / display_data_df.sum().sum()

    pivot_columns = list(display_data_df)
    
    if transformation_options.do_drop_zero_rows:
        for idx,row in display_data_df.iterrows() :
            if row.between(-0.00001,0.00001).all():
                display_data_df.drop(idx,inplace=True)
    
    if transformation_options.do_include_totals_column:
        display_data_df['Total'] = display_data_df.sum(axis=1)
        transformation_options.added_columns.append('Total')

    if transformation_options.matrix_sort_column is not None:
        elements = transformation_options.matrix_sort_column.split('|')
        if len(elements) > 1:
            sort_by = elements[0]
            ascending = elements[1].lower() != 'desc'
        else:
            sort_by = elements[0]
            ascending = True
        
        display_data_df.sort_values(by=sort_by,ascending=ascending,inplace=True)
    else:
        if display_data_df.columns.name == 'Month' and len(display_data_df.columns) == 12 and \
           display_data_df.columns[0] == 'Apr' and display_data_df.columns[11] == 'Sep':
            display_data_df = display_data_df[['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']]
            
    if transformation_options.do_include_totals_row:
        display_data_df.loc['Total']  = display_data_df.sum()

    if transformation_options.matrix_sort_row is not None:
        elements = transformation_options.matrix_sort_row.split('|')
        if len(elements) > 1:
            sort_by = elements[0]
            ascending = elements[1].lower() != 'desc'
        else:
            sort_by = elements[0]
            ascending = True
        
        display_data_df.sort_values(by=sort_by,ascending=ascending,axis=1,inplace=True)
        pivot_columns = list(display_data_df)
        if transformation_options.do_include_totals_column:
            total_series = display_data_df['Total']
            pivot_columns.remove('Total')
            del display_data_df['Total']
            display_data_df['Total'] = total_series

    if transformation_options.derived_column:
        add_derived_columns(display_data_df, transformation_options.derived_column)

    if transformation_options.rename_column:
        display_data_df = rename_columns(transformation_options.rename_column,display_data_df)

    if transformation_options.display_columns:
        rename_columns_dict = {}
        display_columns = []
        for column in transformation_options.display_columns:
            column_elements = column.split('|')
            if len(column_elements) > 1:
                rename_columns_dict[column_elements[0]] = column_elements[1]
                column = column_elements[0]

            if column.upper() == '<PIVOTCOLUMNS>':
                display_columns.extend(pivot_columns)
            else:
                if column not in list(display_data_df):
                    display_data_df[column] = 0
                display_columns.append(column)
        
        display_data_df = display_data_df[display_columns].rename(columns=rename_columns_dict)
        
    if transformation_options.drop_columns:
        display_data_df.drop(columns=transformation_options.drop_columns,inplace=True)
    
    return display_data_df.reset_index()
    
    
def rename_columns(rename_cols_list,display_data_df):
    rename_dict = {}
    for rename_cols in rename_cols_list:
        if rename_cols is None:
            continue
        if isinstance(rename_cols,str) and rename_cols.startswith('lambda '):
            display_data_df = eval("display_data_df.rename(columns=%s)" % rename_cols)
        else:
            for rename_col in rename_cols:
                old,new = tuple(rename_col.split('='))
                rename_dict[old] = new
        
    if rename_dict:
        display_data_df = display_data_df.rename(columns=rename_dict)
    
    return display_data_df


def get_transformed_data(transformation_options,data_df,client_cache,query_params_df):
    is_group_by = False
    derived_column_names = set()
    transformation_options.added_columns = []

    if transformation_options.pre_derived_column:
        derived_cols,_ = add_derived_columns(data_df, transformation_options.pre_derived_column)
        derived_column_names.update(derived_cols)
        if query_params_df is not None:
            query_params = filter_utils.get_query_params(query_params_df[query_params_df[0].isin(derived_column_names)].values.tolist())
            data_df = filter_utils.filter_query_params(query_params,data_df)
    
    aggregation_columns = []
    if transformation_options.aggregation_type is None:
        aggregation_columns = transformation_options.aggregation_columns if transformation_options.aggregation_columns is None else \
                              None if data_df is None else list(data_df._get_numeric_data())
        display_data_df = data_df
    elif transformation_options.aggregation_type.lower().startswith('matrix'):
        return get_matrix_data(transformation_options, data_df, client_cache)
    elif transformation_options.aggregation_type.lower() == 'groupby':
        if not transformation_options.group_by_columns:
            raise Exception('Please specify Group By Columns in the Transformation Parameters')
        if transformation_options.aggregation_columns:
            aggregation_columns = [] 
            agg_dict = {}
            for aggr_col in transformation_options.aggregation_columns:
                elements = aggr_col.split('|')
                agg_dict[elements[0]] = 'sum' if len(elements)<2 else CUSTOM_AGG_FUNCTIONS.get(elements[1],elements[1])
                aggregation_columns.append(elements[0])
            for column in transformation_options.group_by_columns:
                data_df[column].fillna('Unclassified',inplace=True)
            display_data_df = data_df[transformation_options.group_by_columns+aggregation_columns].groupby(transformation_options.group_by_columns).agg(agg_dict).reset_index()
        else:
            display_data_df = data_df.groupby(transformation_options.group_by_columns).sum().reset_index()
            aggregation_columns = [ x for x in list(data_df) if x not in transformation_options.group_by_columns]
        is_group_by = True

    
    # It is possible to aggregate on string columns (e.g. first, last, et.)c
    # Capture numeric aggregation columns so we can apply mathematical calculations
    numeric_agg_cols = [ x for x in data_df.select_dtypes(include=['number']).columns.tolist() if x in aggregation_columns ]

    if transformation_options.do_include_totals_column:
        display_data_df['Total'] = display_data_df[numeric_agg_cols].sum(axis=1)
        transformation_options.added_columns.append('Total')

    if (transformation_options.aggregation_type is None or is_group_by) and transformation_options.do_include_totals_row:
        #non_numeric_columns = [ x for x in list(data_df) if x not in aggregation_columns ]
        display_data_df.loc[display_data_df.shape[0]] = [ None ] * len(list(display_data_df)) 
        for column in list(display_data_df._get_numeric_data()):
            display_data_df.loc[display_data_df.shape[0]-1,column] = display_data_df[column].sum()

    if (transformation_options.aggregation_type is None or is_group_by) and transformation_options.do_include_totals_row:
        display_data_df.iloc[-1,0] = 'Total'
    
    #if transformation_options.derived_column and (transformation_options.aggregation_type is None and not is_group_by):
    if transformation_options.derived_column:
        derived_cols,new_cols = add_derived_columns(display_data_df, transformation_options.derived_column)
        derived_column_names.update(derived_cols)
        transformation_options.added_columns.extend(new_cols)
    
    if query_params_df is not None and not query_params_df.empty:
        query_params = filter_utils.get_query_params(query_params_df[query_params_df[0].isin(derived_column_names)].values.tolist())
        display_data_df = filter_utils.filter_query_params(query_params,display_data_df)    

    if transformation_options.sort_by:
        if not display_data_df.empty:
            sort_cols = []
            asc = []
            for sortby in transformation_options.sort_by:
                elements = sortby.split('|')
                asc.append(elements[1].lower()=='asc' if len(elements)>1 else True)
                sort_cols.append(elements[0])
            
            display_data_df.sort_values(by=sort_cols,ascending=asc,inplace=True)

    if transformation_options.top:
        display_data_df = display_data_df.head(int(transformation_options.top))
        
    rename_columns_dict = {}
    if transformation_options.display_columns:
        display_columns = []
        for column in transformation_options.display_columns:
            column_elements = column.split('|')
            if len(column_elements) > 1:
                rename_columns_dict[column_elements[0]] = column_elements[1]
                column = column_elements[0]

                if column not in list(display_data_df):
                    raise Exception('Display column %s does not exist in the data' % column)
            display_columns.append(column)
        
        if rename_columns_dict:
            aggregation_columns = [rename_columns_dict.get(col, col) for col in aggregation_columns]
        display_data_df = display_data_df[display_columns].rename(columns=rename_columns_dict)
    elif is_group_by:
        display_data_df = display_data_df[transformation_options.group_by_columns + \
                                          aggregation_columns + \
                                          transformation_options.added_columns ]

    if transformation_options.rename_column:
        display_data_df = rename_columns(transformation_options.rename_column,display_data_df)

    # Drop rows for which all columns are 0. Always do this for 'Other' rows or do so for all rows if explicitly requested.
    data_df.select_dtypes(include=['number']).columns.tolist()
    numeric_agg_cols = display_data_df.select_dtypes(include=['number']).columns.tolist()
    if is_group_by:
        numeric_agg_cols = [ x for x in numeric_agg_cols if x not in transformation_options.group_by_columns ]
    drop_zero_rows_mask = pd.Series([ True ] * len(display_data_df),index=display_data_df.index) if transformation_options.do_drop_zero_rows else \
                          None if transformation_options.aggregation_type is None or is_group_by else \
                          False

    if drop_zero_rows_mask is not None:
        if numeric_agg_cols == []:
            for idx,row in display_data_df[drop_zero_rows_mask].iterrows():
                all_empty = True
                for column in aggregation_columns:
                    #column = rename_columns_dict.get(column,column) 
                    if not (pd.isnull(row[column]) or (isinstance(row[column], numbers.Number) and row[column]==0)):
                        all_empty = False
                        break
                if all_empty:
                    display_data_df.drop(idx,inplace=True)
        else:
            for col in numeric_agg_cols:
                rounded_zero_vals = display_data_df[col].fillna(0).between(-0.00001,0.00001) 
                drop_zero_rows_mask = drop_zero_rows_mask & rounded_zero_vals
            
            display_data_df = display_data_df[~drop_zero_rows_mask]

    if transformation_options.post_mask is not None:
        all_mask = None
        for filter_mask in transformation_options.post_mask:
            if filter_mask is None:
                continue
            mask = filter_utils.create_smart_filter_mask(display_data_df, filter_mask)
            all_mask = mask if all_mask is None else all_mask & mask
        
        if all_mask is not None:
            display_data_df = display_data_df[all_mask]

    if transformation_options.post_query is not None:
        for query in transformation_options.post_query:
            if not query:
                continue
            display_data_df = display_data_df.query(query)

    if transformation_options.drop_columns:
        display_data_df.drop(columns=transformation_options.drop_columns,inplace=True)
    
    if transformation_options.do_transpose and not display_data_df.empty:
        display_data_df = display_data_df.transpose().reset_index()

    return display_data_df