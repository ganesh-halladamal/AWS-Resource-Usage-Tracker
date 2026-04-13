"""
CloudWatch utilities for fetching AWS resource metrics.
"""

import os
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
import boto3
from botocore.exceptions import ClientError, BotoCoreError


class CloudWatchUtils:
    """Utility class for CloudWatch operations."""
    
    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self.cloudwatch_clients = {}
        
    def _get_cloudwatch_client(self, region: str):
        """Get or create CloudWatch client for specified region."""
        if region not in self.cloudwatch_clients:
            self.cloudwatch_clients[region] = boto3.client('cloudwatch', region_name=region)
        return self.cloudwatch_clients[region]
    
    def get_cpu_utilization(self, instance_id: str, region: str, 
                           days: int = 7) -> Dict[str, Any]:
        """
        Get CPU utilization metrics for an EC2 instance.
        
        Args:
            instance_id: EC2 instance ID
            region: AWS region
            days: Number of days to look back (default: 7)
            
        Returns:
            Dictionary containing CPU utilization statistics
        """
        try:
            client = self._get_cloudwatch_client(region)
            
            end_time = datetime.utcnow()
            start_time = end_time - timedelta(days=days)
            
            response = client.get_metric_statistics(
                Namespace='AWS/EC2',
                MetricName='CPUUtilization',
                Dimensions=[
                    {
                        'Name': 'InstanceId',
                        'Value': instance_id
                    }
                ],
                StartTime=start_time,
                EndTime=end_time,
                Period=3600,  # 1 hour periods
                Statistics=['Average', 'Maximum', 'Minimum']
            )
            
            if not response['Datapoints']:
                return {
                    'average_cpu': 0.0,
                    'max_cpu': 0.0,
                    'min_cpu': 0.0,
                    'datapoints': 0,
                    'error': 'No CPU data available'
                }
            
            datapoints = response['Datapoints']
            avg_cpu = sum(dp['Average'] for dp in datapoints) / len(datapoints)
            max_cpu = max(dp['Maximum'] for dp in datapoints)
            min_cpu = min(dp['Minimum'] for dp in datapoints)
            
            return {
                'average_cpu': round(avg_cpu, 2),
                'max_cpu': round(max_cpu, 2),
                'min_cpu': round(min_cpu, 2),
                'datapoints': len(datapoints),
                'error': None
            }
            
        except ClientError as e:
            error_code = e.response['Error']['Code']
            self.logger.warning(f"CloudWatch error for instance {instance_id}: {error_code}")
            return {
                'average_cpu': 0.0,
                'max_cpu': 0.0,
                'min_cpu': 0.0,
                'datapoints': 0,
                'error': str(e)
            }
        except BotoCoreError as e:
            self.logger.error(f"BotoCore error for instance {instance_id}: {str(e)}")
            return {
                'average_cpu': 0.0,
                'max_cpu': 0.0,
                'min_cpu': 0.0,
                'datapoints': 0,
                'error': str(e)
            }
    
    def get_network_utilization(self, instance_id: str, region: str, 
                                days: int = 7) -> Dict[str, Any]:
        """
        Get network utilization metrics for an EC2 instance.
        
        Args:
            instance_id: EC2 instance ID
            region: AWS region
            days: Number of days to look back (default: 7)
            
        Returns:
            Dictionary containing network utilization statistics
        """
        try:
            client = self._get_cloudwatch_client(region)
            
            end_time = datetime.utcnow()
            start_time = end_time - timedelta(days=days)
            
            # Get network in and network out metrics
            metrics = ['NetworkIn', 'NetworkOut']
            results = {}
            
            for metric in metrics:
                response = client.get_metric_statistics(
                    Namespace='AWS/EC2',
                    MetricName=metric,
                    Dimensions=[
                        {
                            'Name': 'InstanceId',
                            'Value': instance_id
                        }
                    ],
                    StartTime=start_time,
                    EndTime=end_time,
                    Period=3600,  # 1 hour periods
                    Statistics=['Sum']
                )
                
                if response['Datapoints']:
                    total_bytes = sum(dp['Sum'] for dp in response['Datapoints'])
                    # Convert to MB
                    total_mb = total_bytes / (1024 * 1024)
                    results[metric.lower()] = round(total_mb, 2)
                else:
                    results[metric.lower()] = 0.0
            
            return results
            
        except (ClientError, BotoCoreError) as e:
            self.logger.error(f"Error getting network metrics for {instance_id}: {str(e)}")
            return {'networkin': 0.0, 'networkout': 0.0, 'error': str(e)}
    
    def get_volume_metrics(self, volume_id: str, region: str, 
                          days: int = 7) -> Dict[str, Any]:
        """
        Get EBS volume metrics.
        
        Args:
            volume_id: EBS volume ID
            region: AWS region
            days: Number of days to look back (default: 7)
            
        Returns:
            Dictionary containing volume metrics
        """
        try:
            client = self._get_cloudwatch_client(region)
            
            end_time = datetime.utcnow()
            start_time = end_time - timedelta(days=days)
            
            # Get volume read/write operations
            metrics = ['VolumeReadOps', 'VolumeWriteOps']
            results = {}
            
            for metric in metrics:
                response = client.get_metric_statistics(
                    Namespace='AWS/EBS',
                    MetricName=metric,
                    Dimensions=[
                        {
                            'Name': 'VolumeId',
                            'Value': volume_id
                        }
                    ],
                    StartTime=start_time,
                    EndTime=end_time,
                    Period=3600,  # 1 hour periods
                    Statistics=['Sum']
                )
                
                if response['Datapoints']:
                    total_ops = sum(dp['Sum'] for dp in response['Datapoints'])
                    results[metric.lower()] = int(total_ops)
                else:
                    results[metric.lower()] = 0
            
            return results
            
        except (ClientError, BotoCoreError) as e:
            self.logger.error(f"Error getting volume metrics for {volume_id}: {str(e)}")
            return {'volumereadops': 0, 'volumewriteops': 0, 'error': str(e)}
    
    def check_resource_activity(self, resource_id: str, resource_type: str, 
                               region: str, days: int = 7) -> bool:
        """
        Check if a resource has had any activity in the specified period.
        
        Args:
            resource_id: Resource ID
            resource_type: Type of resource (ec2, ebs)
            region: AWS region
            days: Number of days to look back
            
        Returns:
            True if resource has had activity, False otherwise
        """
        try:
            if resource_type.lower() == 'ec2':
                cpu_metrics = self.get_cpu_utilization(resource_id, region, days)
                network_metrics = self.get_network_utilization(resource_id, region, days)
                
                # Consider active if CPU > 1% or any network activity
                return (cpu_metrics['average_cpu'] > 1.0 or 
                       network_metrics.get('networkin', 0) > 0 or
                       network_metrics.get('networkout', 0) > 0)
            
            elif resource_type.lower() == 'ebs':
                volume_metrics = self.get_volume_metrics(resource_id, region, days)
                
                # Consider active if any read/write operations
                return (volume_metrics.get('volumereadops', 0) > 0 or
                       volume_metrics.get('volumewriteops', 0) > 0)
            
            return False
            
        except Exception as e:
            self.logger.error(f"Error checking activity for {resource_id}: {str(e)}")
            return False
