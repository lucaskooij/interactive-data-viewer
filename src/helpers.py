import pandas as pd
import types


def get_options_info(options_df,default_options,repeatable_options=[]):
    transformation_options = types.SimpleNamespace()
    if options_df is not None:
        if options_df.shape[1] > 2:
            options_df.drop(columns=range(2,options_df.shape[1]),inplace=True)
        options_df.columns = ['Name','Value']
        options_df['Name'] =options_df.Name.str.strip()
    for name,default_value,_ in default_options:
        variable_name = name.replace(' ','_').lower()
        if type(default_value) == bool:
            variable_name = 'do_' + variable_name
        try:
            values = [] if options_df is None else options_df[options_df.Name == name].Value
            if len(values) == 0:
                setattr(transformation_options,variable_name,default_value)
            else:
                for value in values:
                    if value is not None and (pd.isnull(value) or value == ''):
                        value = None
                    if type(default_value) == bool:
                        value = value is not None and value.upper() in ('Y','YES')
                    elif type(default_value) == list and value is not None and not value.startswith('lambda '):
                        value = value.split(',')
                    if name in repeatable_options:
                        value_list = getattr(transformation_options,variable_name,None)
                        if value_list is None:
                            value_list = []
                            setattr(transformation_options,variable_name,value_list)
                        value_list.append(value)
                    else:
                        setattr(transformation_options,variable_name,default_value if value is None else value)
        except:
            setattr(transformation_options,variable_name,default_value)
    
    return transformation_options


def coalesce(*args):
    for arg in args:
        if arg is not None:
            return arg
    return None